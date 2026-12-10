#!/usr/bin/env python3
"""
xApp de réallocation dynamique de ressources radio entre slices (partition STATIC).
Boucle fermée : MESURER (MAC) -> DECIDER (seuils) -> AGIR (E2 slice control).

Unités de partition : pos_low / pos_high du slicing STATIC sont des GROUPES de PRB
(le script de référence utilise 0..13 -> 14 unités pour 106 PRB, soit ~7,6 PRB/unité).

A lancer depuis ~/ieeetestbed/oran/flexric/build-python/examples/xApp/python3/ :
  LD_PRELOAD=/opt/asnfix/libasnfix.so python3 xapp_realloc.py --probe
  LD_PRELOAD=/opt/asnfix/libasnfix.so python3 xapp_realloc.py --mode fixed    --rnti0 0x1234
  LD_PRELOAD=/opt/asnfix/libasnfix.so python3 xapp_realloc.py --mode adaptive --rnti0 0x1234
  python3 xapp_realloc.py --simulate --duration 40      # test de la logique seule

--rnti0 : RNTI du terminal qui reçoit le trafic congestionnant (slice 0).
          Se repère avec --probe pendant un iperf3 vers ce terminal.
"""
import argparse, csv, os, sys, time, threading, traceback

# ============================ PARAMETRES ============================
TOTAL_UNITS    = 14        # unités de partition (pos 0..13 dans le script de réf.)
PRB_PER_UNIT   = 106 / 14  # PRB par unité (à ajuster si TOTAL_PRB différent)
SLOTS_PER_SEC  = 2000      # 30 kHz = 2000 ; 15 kHz = 1000
DL_SLOT_FRAC   = 0.7        # TDD n78 : ~70 % de slots DL (à affiner avec --probe)
INITIAL_SIZES  = [2, 12]   # slice 0 petit : le lien testbed sature vers ~20 Mbit/s, il faut donc le congestionner
SLICE_IDS      = [0, 1]    # identifiants de slice envoyés à la station de base
MIN_UNITS      = 2         # borne minimale par slice
MAX_UNITS      = TOTAL_UNITS - MIN_UNITS * (len(INITIAL_SIZES) - 1)
STEP_UNITS     = 1         # unités déplacées à chaque réallocation
T_CONGESTION   = 0.85      # charge >= seuil -> congestionné
T_UNDERUSE     = 0.30      # charge <= seuil -> sous-utilisé
COOLDOWN_S     = 5.0       # délai minimal entre deux réallocations
PERIOD_S       = 1.0       # période de la boucle
EMA_ALPHA      = 0.5       # lissage de la charge (1 = aucun)
UE_TO_SLICE    = {}        # rempli automatiquement (RNTI -> index de slice)
# ====================================================================


class Controller:
    """Logique de décision pure (indépendante de FlexRIC, testable)."""

    def __init__(self, sizes):
        self.sizes = list(sizes)
        self.load = [0.0] * len(sizes)
        self.last_realloc = -1e9

    def update_load(self, prb_used_per_slice, dt):
        for i, used in enumerate(prb_used_per_slice):
            cap = max(1.0, self.sizes[i] * PRB_PER_UNIT * SLOTS_PER_SEC * DL_SLOT_FRAC * dt)
            u = min(1.0, used / cap)
            self.load[i] = EMA_ALPHA * u + (1 - EMA_ALPHA) * self.load[i]

    def decide(self, now):
        if now - self.last_realloc < COOLDOWN_S:
            return None, "cooldown"
        congested = [i for i, l in enumerate(self.load) if l >= T_CONGESTION]
        under = [i for i, l in enumerate(self.load) if l <= T_UNDERUSE]
        for c in congested:
            if self.sizes[c] + STEP_UNITS > MAX_UNITS:
                continue
            donors = sorted((u for u in under if u != c and
                             self.sizes[u] - STEP_UNITS >= MIN_UNITS),
                            key=lambda k: self.load[k])
            if donors:
                d = donors[0]
                new = list(self.sizes)
                new[c] += STEP_UNITS
                new[d] -= STEP_UNITS
                self.last_realloc = now
                return new, (f"slice{c} congestionné ({self.load[c]:.2f}) <- "
                             f"slice{d} sous-utilisé ({self.load[d]:.2f})")
        return None, "aucune action"


def to_ranges(sizes):
    """Tailles -> [(pos_low, pos_high)] contigus, pos_high inclus."""
    out, start = [], 0
    for s in sizes:
        out.append((start, start + s - 1)); start += s
    return out


class Logger:
    def __init__(self, path):
        self.f = open(path, "w", newline="")
        self.w = csv.writer(self.f)
        n = len(INITIAL_SIZES)
        self.w.writerow(["t", "event"] + [f"load{i}" for i in range(n)] +
                        [f"prb{i}" for i in range(n)] +
                        [f"mbps{i}" for i in range(n)] + ["detail"])
        self.t0 = time.time()

    def log(self, event, ctrl, mbps, detail=""):
        t = round(time.time() - self.t0, 3)
        self.w.writerow([t, event] + [round(l, 3) for l in ctrl.load] + ctrl.sizes +
                        [round(m, 3) for m in mbps] + [detail])
        self.f.flush()
        print(f"[{t:8.2f}s] {event:8s} load={[round(l,2) for l in ctrl.load]} "
              f"units={ctrl.sizes} Mbps={[round(m,2) for m in mbps]} {detail}")


# ============================ COUCHE E2 ============================
class E2Backend:
    def __init__(self):
        import xapp_sdk as ric
        self.ric = ric
        ric.init()
        self.conn = ric.conn_e2_nodes()
        assert len(self.conn) > 0, "Aucun noeud E2 connecté (revoir l'étape 1)"
        self.node = self.conn[0].id
        self.lock = threading.Lock()
        self.last, self.acc_prb, self.acc_bytes = {}, {}, {}
        self.fields, self.applied = {}, []
        be = self

        class MACCb(ric.mac_cb):
            def __init__(self): ric.mac_cb.__init__(self)
            def handle(self, ind):
                with be.lock:
                    for ue in ind.ue_stats:
                        r = ue.rnti
                        if not be.fields:
                            be.fields = {k: getattr(ue, k) for k in dir(ue)
                                         if not k.startswith("_")
                                         and isinstance(getattr(ue, k), (int, float))}
                        prb, byt = ue.dl_aggr_prb, ue.dl_aggr_tbs   # dl_aggr_bytes_sdus reste à 0 sur ce gNB
                        if r in be.last:
                            p0, b0 = be.last[r]
                            be.acc_prb[r] = be.acc_prb.get(r, 0) + max(0, prb - p0)
                            be.acc_bytes[r] = be.acc_bytes.get(r, 0) + max(0, byt - b0)
                        be.last[r] = (prb, byt)

        class SliceCb(ric.slice_cb):
            def __init__(self): ric.slice_cb.__init__(self)
            def handle(self, ind):
                try:
                    dl = ind.slice_stats.dl
                    rng = []
                    if dl.len_slices > 0:
                        for s in dl.slices:
                            if s.params.type == 1:   # STATIC
                                rng.append((s.id, s.params.u.sta.pos_low,
                                            s.params.u.sta.pos_high))
                    with be.lock:
                        be.applied = rng
                except Exception:
                    pass

        self._mac_cb, self._slice_cb = MACCb(), SliceCb()   # garder les références
        self.h_mac = ric.report_mac_sm(self.node, ric.Interval_ms_10, self._mac_cb)
        self.h_slice = ric.report_slice_sm(self.node, ric.Interval_ms_5, self._slice_cb)

    # ---------- mesure ----------
    def wait_ues(self, n, timeout=30):
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self.lock:
                if len(self.last) >= n:
                    return sorted(self.last)
            time.sleep(0.5)
        raise RuntimeError(f"moins de {n} UE vus par le MAC : enregistrer les UE + trafic")

    def read(self, n_slices):
        with self.lock:
            prb, byt = [0.0] * n_slices, [0.0] * n_slices
            for rnti in self.last:
                s = UE_TO_SLICE.get(rnti, 0) % n_slices
                prb[s] += self.acc_prb.get(rnti, 0)
                byt[s] += self.acc_bytes.get(rnti, 0)
            self.acc_prb.clear(); self.acc_bytes.clear()
        return prb, byt

    def applied_ranges(self):
        with self.lock:
            return list(self.applied)

    # ---------- action (même appels que xapp_slice_moni_ctrl.py) ----------
    def apply_partition(self, sizes):
        ric = self.ric
        n = len(sizes)
        msg = ric.slice_ctrl_msg_t()
        msg.type = ric.SLICE_CTRL_SM_V0_ADD            # ADD sur id existant = modification
        dl = ric.ul_dl_slice_conf_t()
        dl.sched_name = "PF"; dl.len_sched_name = 2
        dl.len_slices = n
        slices = ric.slice_array(n)
        for i, (lo, hi) in enumerate(to_ranges(sizes)):
            s = ric.fr_slice_t()
            s.id = SLICE_IDS[i]
            s.label = f"s{i+1}"; s.len_label = len(s.label)
            s.sched = "PF"; s.len_sched = 2
            s.params.type = ric.SLICE_ALG_SM_V0_STATIC
            s.params.u.sta.pos_low = lo
            s.params.u.sta.pos_high = hi
            slices[i] = s
        dl.slices = slices
        msg.u.add_mod_slice.dl = dl
        ric.control_slice_sm(self.node, msg)

    def associate(self, mapping):
        """mapping : {rnti: index_de_slice}"""
        ric = self.ric
        msg = ric.slice_ctrl_msg_t()
        msg.type = ric.SLICE_CTRL_SM_V0_UE_SLICE_ASSOC
        msg.u.ue_slice.len_ue_slice = len(mapping)
        assoc = ric.ue_slice_assoc_array(len(mapping))
        for i, (rnti, sl) in enumerate(mapping.items()):
            a = ric.ue_slice_assoc_t()
            a.rnti = rnti
            a.dl_id = SLICE_IDS[sl]
            assoc[i] = a
        msg.u.ue_slice.ues = assoc
        ric.control_slice_sm(self.node, msg)

    def init_slices(self, sizes, rnti0=None):
        n = len(sizes)
        rntis = self.wait_ues(n)
        if rnti0 is not None and rnti0 in rntis:
            order = [rnti0] + [r for r in rntis if r != rnti0]
        else:
            order = rntis
        UE_TO_SLICE.clear()
        for i, r in enumerate(order[:n]):
            UE_TO_SLICE[r] = i
        print("Association RNTI -> slice :",
              {hex(r): s for r, s in UE_TO_SLICE.items()})
        self.apply_partition(sizes)
        time.sleep(2)
        self.associate(UE_TO_SLICE)
        time.sleep(2)

    def close(self):
        try:
            self.ric.rm_report_mac_sm(self.h_mac)
            self.ric.rm_report_slice_sm(self.h_slice)
        except Exception:
            pass


class SimBackend:
    """Backend simulé : slice0 demande 40 Mbit/s, slice1 au repos."""
    MBPS_PER_UNIT = 2.7
    def __init__(self): self.sizes = list(INITIAL_SIZES); self.t = time.time()
    def read(self, n):
        dt = time.time() - self.t; self.t = time.time()
        cap = [s * PRB_PER_UNIT * SLOTS_PER_SEC * DL_SLOT_FRAC * dt for s in self.sizes]
        prb = [cap[0], cap[1] * 0.05]
        byt = [min(40e6, self.sizes[0] * self.MBPS_PER_UNIT * 1e6) / 8 * dt, 1e6 / 8 * dt]
        return prb, byt
    def apply_partition(self, sizes): self.sizes = list(sizes)
    def init_slices(self, sizes, rnti0=None): pass
    def applied_ranges(self): return [(SLICE_IDS[i], lo, hi) for i, (lo, hi) in enumerate(to_ranges(self.sizes))]
    def close(self): pass


# ============================ PROBE ============================
def probe():
    be = E2Backend()
    time.sleep(3)
    with be.lock:
        f = dict(be.fields)
    print("Champs numériques d'un UE (MAC) :")
    for k in sorted(f): print(f"  {k:30s} = {f[k]}")
    with be.lock: be.acc_prb.clear(); be.acc_bytes.clear()
    t0 = time.time(); time.sleep(5); dt = time.time() - t0
    with be.lock:
        prb, byt = dict(be.acc_prb), dict(be.acc_bytes)
    print(f"\nSur {dt:.1f} s, par terminal (RNTI) :")
    for r in sorted(be.last):
        p, b = prb.get(r, 0), byt.get(r, 0)
        print(f"  RNTI {hex(r)} : PRB DL = {p:.0f}  octets = {b:.0f}  "
              f"-> {b*8/dt/1e6:.2f} Mbit/s, {p/(dt*SLOTS_PER_SEC):.1f} PRB/slot")
    print("\nLe RNTI qui reçoit le trafic iperf3 est celui du slice congestionné (--rnti0).")
    print(f"Si PRB/slot plafonne, DL_SLOT_FRAC ~ (PRB/slot max) / {106}.")
    print("Plages de slice actuellement vues :", be.applied_ranges())
    be.close()


# ============================ BOUCLE ============================
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["fixed", "adaptive"], default="adaptive")
    ap.add_argument("--simulate", action="store_true")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--rnti0", type=lambda x: int(x, 0), default=None)
    ap.add_argument("--duration", type=float, default=0, help="0 = jusqu'à Ctrl-C")
    ap.add_argument("--out", default=None)
    ap.add_argument("--sizes", default=None,
                    help="partition initiale en unités, ex. 3,11 (somme = 14)")
    a = ap.parse_args()
    if a.sizes:
        sz = [int(x) for x in a.sizes.split(",")]
        assert len(sz) == len(INITIAL_SIZES) and sum(sz) == TOTAL_UNITS, \
            f"--sizes doit contenir {len(INITIAL_SIZES)} valeurs de somme {TOTAL_UNITS}"
        INITIAL_SIZES[:] = sz

    if a.probe:
        return probe()

    out = a.out or f"run_{a.mode}_{int(time.time())}.csv"
    be = SimBackend() if a.simulate else E2Backend()
    ctrl, log, n = Controller(INITIAL_SIZES), None, len(INITIAL_SIZES)
    try:
        be.init_slices(ctrl.sizes, a.rnti0)
        log = Logger(out)
        log.log("INIT", ctrl, [0] * n, f"ranges={to_ranges(ctrl.sizes)} "
                f"applied={be.applied_ranges()}")
        be.read(n); t_prev = t_start = time.time()
        while a.duration == 0 or time.time() - t_start < a.duration:
            time.sleep(PERIOD_S)
            now = time.time(); dt = now - t_prev; t_prev = now
            prb, byt = be.read(n)
            ctrl.update_load(prb, dt)
            mbps = [b * 8 / dt / 1e6 for b in byt]
            log.log("MEASURE", ctrl, mbps)
            if a.mode == "adaptive":
                t_dec = time.time()
                new, why = ctrl.decide(now)
                if new:
                    be.apply_partition(new)
                    reaction = time.time() - t_dec
                    ctrl.sizes = new
                    time.sleep(0.5)
                    ok = [(SLICE_IDS[i], lo, hi) for i, (lo, hi) in enumerate(to_ranges(new))]
                    got = be.applied_ranges()
                    status = "CONFIRME" if sorted(got) == sorted(ok) else "NON-CONFIRME"
                    log.log("REALLOC", ctrl, mbps,
                            f"{why} | envoye={ok} | vu_gNB={got} [{status}] | "
                            f"reaction={reaction:.3f}s")
    except KeyboardInterrupt:
        pass
    except Exception:
        print("\n*** ERREUR dans la boucle de la xApp ***")
        traceback.print_exc()
    finally:
        try:
            be.apply_partition(INITIAL_SIZES)   # restaure la partition initiale
        except Exception:
            print("(restauration de la partition impossible)")
        print(f"\nLog écrit dans {out}")
        sys.stdout.flush()
        # Désabonnement propre : ne pas quitter sans le faire, sinon des abonnements
        # restent actifs côté RIC/gNB et le run suivant peut expirer à l'abonnement.
        # (Le journal CSV est déjà écrit : un éventuel abort de la bibliothèque est sans effet sur les résultats.)
        be.close()


if __name__ == "__main__":
    main()

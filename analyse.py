#!/usr/bin/env python3
"""
Analyse des campagnes : fixe vs adaptatif (une ou plusieurs répétitions).

Usage : python3 analyse.py [--slice 0] [--dir .] [--thr 1.0]
  - apparie run_fixed_*.csv et run_adaptive_*.csv dans l'ordre chronologique
  - produit pour chaque paire : fig_debit_<k>.png et fig_allocation_<k>.png
  - produit fig_debit_moyenne.png (moyenne ± écart-type sur toutes les répétitions)
  - écrit summary_runs.csv (une ligne par run) et summary_stats.md (tableau pour le rapport)
Tous les temps sont comptés depuis le début de la mesure (ligne INIT).
Le début du trafic est détecté automatiquement : 1er échantillon au-dessus de --thr Mbit/s.
"""
import argparse, glob, os, re, warnings
warnings.filterwarnings("ignore", category=RuntimeWarning)
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

PRB_PER_UNIT = 106 / 14
ap = argparse.ArgumentParser()
ap.add_argument("--slice", type=int, default=0, help="slice congestionné")
ap.add_argument("--dir", default=".")
ap.add_argument("--thr", type=float, default=1.0, help="seuil de détection du trafic (Mbit/s)")
a = ap.parse_args()
c = a.slice
col = f"mbps{c}"


def files(mode):
    return sorted(glob.glob(os.path.join(a.dir, f"run_{mode}_*.csv")))


def metrics(path, mode):
    df = pd.read_csv(path)
    m = df[df.event == "MEASURE"].reset_index(drop=True)
    re_ = df[df.event == "REALLOC"]
    act = m[m[col] > a.thr]
    r = {"file": os.path.basename(path), "mode": mode, "n_realloc": len(re_)}
    if act.empty:
        r.update(t_start=np.nan, mean_traffic=np.nan, mean_last20=np.nan)
        return df, m, re_, r
    ts, te = act.t.iloc[0], act.t.iloc[-1]
    w = m[(m.t >= ts) & (m.t <= te)]
    r.update(t_start=ts, mean_traffic=w[col].mean(),
             mean_last20=m[(m.t > te - 20) & (m.t <= te)][col].mean(),
             max_load=w[f"load{c}"].max(), units_final=int(df[f"prb{c}"].iloc[-1]))
    if len(re_):
        t0 = re_.t.iloc[0]
        r["t_first_realloc"] = t0
        r["mean_before"] = m[(m.t >= ts) & (m.t < t0)][col].mean()
        r["mean_after"] = m[(m.t > t0 + 3) & (m.t <= te)][col].mean()
        rt = re_.detail.str.extract(r"reaction=([0-9.]+)s")[0].astype(float)
        r["reaction_s"] = rt.mean()
        r["confirmed"] = int(re_.detail.str.contains("CONFIRME").sum()
                             - re_.detail.str.contains("NON-CONFIRME").sum())
    return df, m, re_, r


fixed, adap = files("fixed"), files("adaptive")
if not fixed or not adap:
    raise SystemExit("Il faut au moins un run_fixed_*.csv et un run_adaptive_*.csv")
rows, F, A = [], [], []
for p in fixed:
    d, m, r_, r = metrics(p, "fixed"); rows.append(r); F.append((d, m, r_, r))
for p in adap:
    d, m, r_, r = metrics(p, "adaptive"); rows.append(r); A.append((d, m, r_, r))
pd.DataFrame(rows).to_csv("summary_runs.csv", index=False)

# ---------- figures par paire ----------
for k in range(min(len(F), len(A))):
    (df_f, mf, _, rf), (df_a, ma, re_a, ra) = F[k], A[k]
    plt.figure(figsize=(9, 4.2))
    for m, lab, colr in [(mf, "Partition fixe", "tab:blue"), (ma, "xApp (partition ajustée)", "tab:orange")]:
        plt.plot(m.t, m[col], color=colr, alpha=.25)
        plt.plot(m.t, m[col].rolling(5, min_periods=1, center=True).mean(), color=colr, lw=2, label=lab)
    for j, t in enumerate(re_a.t):
        plt.axvline(t, color="r", ls="--", alpha=.6, label="Réallocation" if j == 0 else None)
    plt.xlabel("Temps (s)"); plt.ylabel("Débit (Mbit/s)")
    plt.title(f"Débit du slice congestionné (slice {c}), répétition {k+1}  (trait fin : brut, trait épais : moyenne glissante 5 s)", fontsize=9)
    plt.legend(); plt.grid(alpha=.3); plt.tight_layout(); plt.savefig(f"fig_debit_{k+1}.png", dpi=150); plt.close()

    plt.figure(figsize=(9, 4.2))
    d = df_a[df_a.event.isin(["INIT", "MEASURE", "REALLOC"])]
    for cc in [x for x in d.columns if x.startswith("prb")]:
        plt.step(d.t, d[cc] * PRB_PER_UNIT, where="post", lw=2, label=cc.replace("prb", "Slice "))
    for t in re_a.t:
        plt.axvline(t, color="r", ls="--", alpha=.3)
    plt.xlabel("Temps (s)"); plt.ylabel("Blocs de ressources (PRB)")
    plt.title("Allocation de chaque slice au cours du temps (xApp active ; 1 unité ≈ 7,6 PRB)", fontsize=10)
    plt.legend(); plt.grid(alpha=.3); plt.tight_layout(); plt.savefig(f"fig_allocation_{k+1}.png", dpi=150); plt.close()


# ---------- moyenne sur les répétitions, alignée sur le début du trafic ----------
def aligned(runs):
    grid = np.arange(-8, 60, 1.0); curves = []
    for _, m, _, r in runs:
        if np.isnan(r["t_start"]): continue
        curves.append(np.interp(grid, m.t - r["t_start"], m[col], left=np.nan, right=np.nan))
    return grid, np.array(curves)

plt.figure(figsize=(9, 4.2))
for runs, lab, colr in [(F, "Partition fixe", "tab:blue"), (A, "xApp (partition ajustée)", "tab:orange")]:
    g, cv = aligned(runs)
    if len(cv):
        mu, sd = np.nanmean(cv, 0), np.nanstd(cv, 0)
        plt.plot(g, mu, color=colr, lw=2, label=f"{lab} (n={len(cv)})")
        plt.fill_between(g, mu - sd, mu + sd, color=colr, alpha=.15)
for _, _, re_a, ra in A:
    for t in re_a.t:
        plt.axvline(t - ra["t_start"], color="r", ls="--", alpha=.2)
plt.xlabel("Temps depuis le début du trafic (s)"); plt.ylabel("Débit (Mbit/s)")
plt.title(f"Débit du slice {c} : moyenne ± écart-type sur les répétitions")
plt.legend(); plt.grid(alpha=.3); plt.tight_layout(); plt.savefig("fig_debit_moyenne.png", dpi=150); plt.close()

# ---------- tableau récapitulatif ----------
def ms(vals):
    v = pd.Series(vals).dropna().astype(float)
    return "n/a" if v.empty else (f"{v.mean():.2f}" if len(v) == 1 else f"{v.mean():.2f} ± {v.std(ddof=1):.2f}")

R = pd.DataFrame(rows); rf, ra = R[R["mode"] == "fixed"], R[R["mode"] == "adaptive"]
col_or_nan = lambda df, k: df[k] if k in df else pd.Series(dtype=float)
lines = ["| Indicateur | Partition fixe | xApp adaptative |", "|---|---|---|",
         f"| Répétitions | {len(rf)} | {len(ra)} |",
         f"| Débit moyen pendant le trafic (Mbit/s) | {ms(rf.mean_traffic)} | {ms(ra.mean_traffic)} |",
         f"| Débit moyen sur les 20 dernières s (Mbit/s) | {ms(rf.mean_last20)} | {ms(ra.mean_last20)} |",
         f"| Débit avant 1re réallocation (Mbit/s) | n/a | {ms(col_or_nan(ra, 'mean_before'))} |",
         f"| Débit après 1re réallocation (Mbit/s) | n/a | {ms(col_or_nan(ra, 'mean_after'))} |",
         f"| Nombre de réallocations | 0 | {ms(ra.n_realloc)} |",
         f"| Temps de réaction (s) | n/a | {ms(col_or_nan(ra, 'reaction_s'))} |",
         f"| Unités finales du slice {c} | {ms(col_or_nan(rf, 'units_final'))} | {ms(col_or_nan(ra, 'units_final'))} |"]
gain = (ra.mean_last20.mean() / rf.mean_last20.mean() - 1) * 100 if rf.mean_last20.mean() > 0 else np.nan
lines.append(f"| Gain de débit (20 dernières s) | n/a | {gain:+.1f} % |")
open("summary_stats.md", "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
print("\nFichiers : summary_runs.csv, summary_stats.md, fig_debit_*.png, fig_allocation_*.png, fig_debit_moyenne.png")

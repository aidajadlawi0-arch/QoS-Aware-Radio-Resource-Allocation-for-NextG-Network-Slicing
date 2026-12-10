#!/bin/bash
# Balayage : débit du slice 0 en fonction de sa taille (partition FIXE).
# Sert à vérifier que la taille du slice limite réellement le débit.
# Usage : ./balayage.sh <adresse_ue1> <rnti_ue1> [tailles="1 2 3 4 6"] [debit_udp=40M]
# Exemple : ./balayage.sh 10.45.0.181 0x32e5
UE1_IP=${1:?adresse de ue1}
RNTI0=${2:?RNTI de ue1}
TAILLES=${3:-"1 2 3 4 6"}
RATE=${4:-40M}
mkdir -p balayage
for U in $TAILLES; do
    echo; echo "=== slice 0 = $U unités, slice 1 = $((14-U)) unités ==="
    SIZES="$U,$((14-U))" DUR=50 TRAFIC=40 ./run_scenario.sh fixed "$UE1_IP" "$RNTI0" "$RATE"
    f=$(ls -t run_fixed_*.csv | head -1)
    mv "$f" "balayage/run_U${U}.csv"
    rm -f iperf_fixed_*.txt xapp_fixed_*.log srv_fixed_*.log ping_fixed_*.txt tstart_fixed_*.txt
    sleep 15
done
python3 - << 'PY'
import glob, re, pandas as pd
print("\nDébit du slice 0 en régime établi (partition fixe) :")
print(f"{'unités':>7} {'débit moyen':>13} {'écart-type':>11} {'load moyen':>11}")
for f in sorted(glob.glob("balayage/run_U*.csv"), key=lambda x: int(re.findall(r"U(\d+)", x)[0])):
    d = pd.read_csv(f); m = d[d.event == "MEASURE"]
    act = m[m.mbps0 > 1.0]
    if act.empty: continue
    t0 = act.t.iloc[0]; w = m[(m.t >= t0 + 8) & (m.t <= t0 + 38)]
    print(f"{re.findall(r'U(\d+)', f)[0]:>7} {w.mbps0.mean():>10.1f} Mb {w.mbps0.std():>8.1f} Mb {w.load0.mean():>11.2f}")
PY

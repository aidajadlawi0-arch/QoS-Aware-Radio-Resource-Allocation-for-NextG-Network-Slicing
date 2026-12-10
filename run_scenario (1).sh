#!/bin/bash
# Scénario de congestion : ue1 (slice 0) reçoit un fort trafic DL, ue2 (slice 1) au repos.
# Usage : ./run_scenario.sh fixed|adaptive <adresse_ue1> <rnti_ue1> [debit_udp]
# Exemple : ./run_scenario.sh adaptive 10.45.0.84 0xb661 40M
# Lancer depuis ~/ieeetestbed/oran/flexric/build-python/examples/xApp/python3/
MODE=${1:-fixed}
UE1_IP=${2:?adresse de ue1}
RNTI0=${3:?RNTI de ue1 (ex: 0xb661)}
RATE=${4:-40M}
DUR=${DUR:-90}              # durée de mesure de la xApp (s), comptée après l'initialisation
TRAFIC=${TRAFIC:-70}           # durée du trafic (s)
SIZES=${SIZES:-}    # partition initiale optionnelle, ex. SIZES=3,11
TS=$(date +%s)
LOG="xapp_${MODE}_${TS}.log"

sudo pkill iperf3 2>/dev/null; sleep 1
sudo ip netns exec ue1 iperf3 -s -D --logfile /tmp/iperf_srv.log
sleep 1

LD_PRELOAD=/opt/asnfix/libasnfix.so python3 -u xapp_realloc.py \
    --mode "$MODE" --rnti0 "$RNTI0" ${SIZES:+--sizes $SIZES} --duration $DUR --out "run_${MODE}_${TS}.csv" > "$LOG" 2>&1 &
XPID=$!
tail -n +1 -f "$LOG" &
TPID=$!
trap 'kill $TPID $XPID 2>/dev/null; sudo pkill iperf3; exit 130' INT

# Attendre la fin de l'initialisation des slices (ligne INIT) avant de compter les 10 s à vide
for i in $(seq 1 90); do
    grep -q " INIT " "$LOG" && break
    kill -0 $XPID 2>/dev/null || { echo "xApp arrêtée pendant l'initialisation, voir $LOG"; kill $TPID; exit 1; }
    sleep 1
done
sleep 10            # 10 s à vide : référence au repos

sudo ip netns exec ue2 iperf3 -c "$UE1_IP" -u -b "$RATE" -t $TRAFIC -i 1 > "iperf_${MODE}_${TS}.txt"
wait $XPID
sleep 5          # laisser le RIC se désabonner proprement
sleep 1; kill $TPID 2>/dev/null
sudo pkill iperf3
echo "Terminé : run_${MODE}_${TS}.csv  iperf_${MODE}_${TS}.txt  $LOG"

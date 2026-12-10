#!/bin/bash
# Campagne complète : N répétitions (fixe puis adaptatif) puis analyse.
# Usage : ./campagne.sh <adresse_ue1> <rnti_ue1> [N=3] [debit_udp=40M]
# Exemple : ./campagne.sh 10.45.0.179 0xc964 3 40M
UE1_IP=${1:?adresse de ue1}
RNTI0=${2:?RNTI de ue1}
N=${3:-3}
RATE=${4:-40M}

echo "== Pré-vérification : le trafic doit passer de ue2 vers ue1 =="
sudo pkill iperf3 2>/dev/null; sleep 1
sudo ip netns exec ue1 iperf3 -s -D --logfile /tmp/iperf_srv.log; sleep 1
if ! sudo ip netns exec ue2 iperf3 -c "$UE1_IP" -u -b 10M -t 3 > /tmp/iperf_check.txt 2>&1; then
    echo "!!! iperf3 ne passe pas (voir ci-dessous). Corriger avant de lancer la campagne."
    cat /tmp/iperf_check.txt; sudo pkill iperf3; exit 1
fi
sudo pkill iperf3; sleep 2
echo "OK, trafic fonctionnel."

for i in $(seq 1 "$N"); do
    echo; echo "================ Répétition $i / $N : partition fixe ================"
    ./run_scenario.sh fixed "$UE1_IP" "$RNTI0" "$RATE"; sleep 20
    echo; echo "================ Répétition $i / $N : xApp adaptative ================"
    ./run_scenario.sh adaptive "$UE1_IP" "$RNTI0" "$RATE"; sleep 20
done

echo; echo "================ Analyse ================"
python3 analyse.py

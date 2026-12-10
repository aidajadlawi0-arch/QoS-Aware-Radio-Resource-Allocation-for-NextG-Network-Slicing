#!/bin/bash
# Trouve automatiquement le RNTI de ue1 (celui qui reçoit le trafic).
# Usage : ./sonde_rnti.sh <adresse_ue1>      ex : ./sonde_rnti.sh 10.45.0.179
UE1_IP=${1:?adresse de ue1}
sudo pkill iperf3 2>/dev/null; sleep 1
sudo ip netns exec ue1 iperf3 -s -D --logfile /tmp/iperf_srv.log; sleep 1
sudo ip netns exec ue2 iperf3 -c "$UE1_IP" -u -b 20M -t 25 > /tmp/iperf_probe.txt 2>&1 &
sleep 8
if grep -qi "error" /tmp/iperf_probe.txt; then
    echo "!!! iperf3 a échoué :"; cat /tmp/iperf_probe.txt
    sudo pkill iperf3; exit 1
fi
OUT=$(LD_PRELOAD=/opt/asnfix/libasnfix.so python3 -u xapp_realloc.py --probe 2>&1)
echo "$OUT" | sed -n '/^Sur /,/^Plages/p'
RNTI=$(echo "$OUT" | grep -E "^ +RNTI 0x" \
        | sed -E 's/.*RNTI (0x[0-9a-fA-F]+) .*-> ([0-9.]+) Mbit.*/\2 \1/' | sort -rn | head -1 | awk '{print $2}')
wait
sudo pkill iperf3
if [ -z "$RNTI" ]; then echo "!!! RNTI introuvable (la xApp a-t-elle joint le RIC ?)"; exit 1; fi
echo
echo ">>> RNTI de ue1 : $RNTI"
echo ">>> Lancer ensuite : ./campagne.sh $UE1_IP $RNTI 3"

#!/usr/bin/env bash
# Pemakaian: scripts/cpu_test.sh <skenario> <cpu_request> <cpu_limit> [ulangan]
# Contoh   : scripts/cpu_test.sh A 1 1 3
set -euo pipefail
NS=rapatku
SKEN=$1; REQ=$2; LIM=$3; N=${4:-3}
OUT=hasil_cpu.csv
[ -f "$OUT" ] || echo "skenario,ulangan,cpu_request,cpu_limit,seconds,d_periods,d_throttled,d_throttled_usec" > "$OUT"

kubectl -n "$NS" set resources deploy/asr-service --requests=cpu="$REQ" --limits=cpu="$LIM"
kubectl -n "$NS" rollout status deploy/asr-service --timeout=180s
sleep 5

cstat() { kubectl -n "$NS" exec deploy/asr-service -- cat /sys/fs/cgroup/cpu.stat; }
field() { echo "$1" | awk -v k="$2" '$1==k {print $2}'; }

for i in $(seq 1 "$N"); do
  b=$(cstat)
  r=$(kubectl -n "$NS" exec deploy/asr-service -- python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/work?units=40&procs=2').read().decode())")
  a=$(cstat)
  sec=$(echo "$r" | grep -o '"seconds": [0-9.]*' | awk '{print $2}')
  dp=$(( $(field "$a" nr_periods) - $(field "$b" nr_periods) ))
  dt=$(( $(field "$a" nr_throttled) - $(field "$b" nr_throttled) ))
  du=$(( $(field "$a" throttled_usec) - $(field "$b" throttled_usec) ))
  echo "$SKEN,$i,$REQ,$LIM,$sec,$dp,$dt,$du" | tee -a "$OUT"
done

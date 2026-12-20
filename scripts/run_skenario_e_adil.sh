#!/usr/bin/env bash
# Menjalankan SATU skenario eksperimen Resource Management pada cluster kind dan menyimpan data mentah ke hasil/.
# Pakai:  scripts/run_skenario.sh <a|b|c|d|e> <pengguna> <detik> <audio> [ulangan]
# Contoh: scripts/run_skenario.sh b 4 300 data/test/asr/rapat/rapat-01.wav 3
# Prasyarat: cluster kind jalan (make kind-up), image sudah dimuat (make kind-load), model Qwen sudah ditarik (pod summarizer Ready),
#            locust terpasang (pip install -r scripts/requirements-loadtest.txt), kubectl port 8080 terbuka (extraPortMappings kind).
set -euo pipefail
cd "$(dirname "$0")/.."
S="${1:?skenario a-e}"; USERS="${2:?jumlah pengguna}"; DUR="${3:?durasi detik}"; AUDIO="${4:?file audio}"; N="${5:-1}"
NS=rapatku; OUT=hasil; mkdir -p "$OUT"
[ -f "$AUDIO" ] || { echo "audio tidak ada: $AUDIO"; exit 1; }
[ -d "k8s/overlays/skenario-e-adil" ] || { echo "skenario tidak dikenal: $S"; exit 1; }

NODE_CPU=$(kubectl get nodes -o jsonpath='{.items[0].status.allocatable.cpu}')
echo ">> node: $NODE_CPU core allocatable. Skenario E butuh >= 5 core (2 replika asr x 2 CPU + service lain)."

echo ">> terapkan skenario $S"
kubectl apply -k "k8s/overlays/skenario-e-adil"
# skenario selain E tidak boleh meninggalkan HPA dari skenario sebelumnya
[ "$S" = e ] || kubectl -n $NS delete hpa asr-service --ignore-not-found
kubectl -n $NS rollout restart deploy/asr-service
kubectl -n $NS rollout status deploy/asr-service --timeout=600s
kubectl -n $NS wait --for=condition=Ready pod -l app=summarizer-service --timeout=600s
kubectl -n $NS wait --for=condition=Ready pod -l app=asr-service --timeout=600s
sleep 10

for i in $(seq 1 "$N"); do
  TAG="skenario-${S}_u${USERS}_r${i}"
  echo ">> $TAG"
  # snapshot cgroup SEBELUM (semua pod asr; HPA bisa menambah pod saat uji)
  snap() { for p in $(kubectl -n $NS get pod -l app=asr-service -o name); do
      echo "$p $(kubectl -n $NS exec "$p" -c asr -- cat /sys/fs/cgroup/cpu.stat 2>/dev/null | tr '\n' ' ')"; done; }
  snap > "$OUT/$TAG.cpustat_before.txt"
  ( while sleep 15; do date +%s; kubectl -n $NS top pod 2>/dev/null; done > "$OUT/$TAG.top.txt" ) & TOPPID=$!
  ( while sleep 10; do echo "$(date +%s) replika=$(kubectl -n $NS get deploy asr-service -o jsonpath='{.status.readyReplicas}')"; done > "$OUT/$TAG.replicas.txt" ) & REPPID=$!
  echo "id,status,audio_seconds,asr_seconds,rtf,worker,e2e_seconds" > "$OUT/$TAG.jobs.csv"
  JOBS_LOG="$OUT/$TAG.jobs.csv" AUDIO_FILE="$AUDIO" locust -f scripts/locustfile.py --headless -u "$USERS" -r "$USERS" -t "${DUR}s" \
      --csv "$OUT/$TAG" --csv-full-history || true
  kill $TOPPID $REPPID 2>/dev/null || true
  snap > "$OUT/$TAG.cpustat_after.txt"
  kubectl -n $NS get pod -l app=asr-service -o json | python3 -c '
import json,sys
for p in json.load(sys.stdin)["items"]:
    for c in p["status"].get("containerStatuses",[]):
        t=(c.get("lastState") or {}).get("terminated") or {}
        print(p["metadata"]["name"],"restart=%d"%c["restartCount"],"lastReason=%s"%t.get("reason","-"),"exit=%s"%t.get("exitCode","-"))
' > "$OUT/$TAG.restarts.txt"
  sleep 20
done
echo ">> selesai. Data mentah ada di $OUT/. Ringkas dengan: python3 scripts/analyze_results.py"

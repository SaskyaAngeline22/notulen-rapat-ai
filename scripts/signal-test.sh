#!/usr/bin/env bash
# Eksperimen graceful shutdown asr-service. Butuh berkas audio ucapan nyata (>= 1-2 menit agar sempat dihentikan).
# Pakai:  ./scripts/signal-test.sh data/test/rapat.wav  [requeue|drain]
set -euo pipefail
cd "$(dirname "$0")/.."
AUDIO="${1:?pakai: $0 <audio> [requeue|drain]}"; MODE="${2:-requeue}"
export SHUTDOWN_MODE="$MODE"
sed -i.bak "s/SHUTDOWN_MODE: .*/SHUTDOWN_MODE: $MODE/" docker-compose.yml && rm -f docker-compose.yml.bak
docker compose up -d --build
echo "menunggu model dimuat..."; until docker compose logs asr-service 2>&1 | grep -q "dimuat"; do sleep 2; done
id=$(curl -s -F "file=@${AUDIO}" localhost:8000/jobs | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
echo "job=$id"
until curl -s localhost:8000/jobs/$id | grep -q '"transcribing"'; do sleep 1; done
sleep 5
cid=$(docker compose ps -q asr-service)
echo "status sebelum stop: $(curl -s localhost:8000/jobs/$id | python3 -c 'import sys,json;print(json.load(sys.stdin)["status"])')"
start=$(date +%s.%N)
docker compose stop asr-service            # SIGTERM -> tunggu stop_grace_period -> SIGKILL
end=$(date +%s.%N)
echo "mode=$MODE  lama stop: $(echo "$end - $start" | bc) dtk"
echo "exit code: $(docker inspect -f '{{.State.ExitCode}}' "$cid")   (0=graceful, 137=SIGKILL)"
echo "status job: $(curl -s localhost:8000/jobs/$id | python3 -c 'import sys,json;print(json.load(sys.stdin)["status"])')  (requeue->queued, drain->summarizing/done)"
echo "--- log ---"; docker compose logs --no-color asr-service | tail -n 10
echo "Nyalakan lagi: docker compose up -d asr-service  (di mode requeue, job otomatis dilanjutkan)"

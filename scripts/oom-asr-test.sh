#!/usr/bin/env bash
# Skenario D: jalankan inferensi Whisper pada beberapa batas memori dan amati OOM kill.
# Pakai:  ./scripts/oom-asr-test.sh data/test/asr/rapat/rapat-01.wav "768m 1g 2g 3g"
# Prasyarat: image asr-service sudah dibuild (docker compose build asr-service) dan volume models sudah berisi model
# (jalankan sistem sekali: docker compose up -d asr-service). BELUM diuji dengan model nyata oleh penulis skrip.
set -uo pipefail
cd "$(dirname "$0")/.."
AUDIO="${1:?pakai: $0 <audio> [\"768m 1g 2g 3g\"]}"; LIMITS="${2:-768m 1g 2g 3g}"
set -a; [ -f .env ] && source <(grep -E '^(GHCR_OWNER|TAG)=' .env | sed 's/[[:space:]]*#.*//'); set +a
IMG="ghcr.io/${GHCR_OWNER:-OWNER}/dockerlab-asr-service:${TAG:-latest}"
VOL="notulen_models"      # <nama project compose>_models
printf '%-8s %-10s %-10s %-22s %s\n' LIMIT EXIT OOMKILLED "PUNCAK_TERLIHAT(MiB)" "TAHAP_TERAKHIR"
for lim in $LIMITS; do
  name="oom-asr-$lim"; docker rm -f "$name" >/dev/null 2>&1
  out=$(docker run -i --name "$name" --memory="$lim" --memory-swap="$lim" --cpus=2 --tmpfs /tmp \
        -v "$VOL":/models -v "$(realpath "$AUDIO")":/in/audio:ro --entrypoint python "$IMG" - 2>&1 <<'PY'
import os, subprocess, time
def peak(tag):
    p = int(open("/sys/fs/cgroup/memory.peak").read())
    print(f"STAGE {tag} peak_mib={p/2**20:.0f}", flush=True)
peak("start")
subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-y","-i","/in/audio","-ac","1","-ar","16000","/tmp/a.wav"], check=True)
peak("ffmpeg_selesai")
from faster_whisper import WhisperModel
m = WhisperModel("small", device="cpu", compute_type="int8", download_root="/models")
peak("model_dimuat")
segs, info = m.transcribe("/tmp/a.wav", language="id", vad_filter=True, beam_size=5)
n = 0
for s in segs:
    n += 1
    if n % 10 == 0: peak(f"segmen_{n}")
peak("selesai")
PY
)
  code=$(docker inspect -f '{{.State.ExitCode}}' "$name"); oom=$(docker inspect -f '{{.State.OOMKilled}}' "$name")
  last=$(echo "$out" | grep '^STAGE' | tail -1)
  printf '%-8s %-10s %-10s %-22s %s\n' "$lim" "$code" "$oom" "$(echo "$last" | sed -n 's/.*peak_mib=//p')" "$(echo "$last" | awk '{print $2}')"
  docker rm "$name" >/dev/null
done
echo "exit 137 + OOMKilled=true = dibunuh OOM killer (SIGKILL). Tahap terakhir menunjukkan di mana kehabisan memori."

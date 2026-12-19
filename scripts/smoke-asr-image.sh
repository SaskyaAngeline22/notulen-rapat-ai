#!/usr/bin/env bash
# Membuktikan image asr-service tidak butuh internet saat start: jalankan TANPA jaringan dan tunggu model termuat.
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; [ -f .env ] && source <(grep -E '^(GHCR_OWNER|TAG)=' .env | sed 's/[[:space:]]*#.*//'); set +a
IMG="ghcr.io/${GHCR_OWNER:-saskyaangeline22}/dockerlab-asr-service:${TAG:-latest}"
docker rm -f asr-smoke >/dev/null 2>&1
docker run -d --name asr-smoke --network none --read-only --tmpfs /tmp "$IMG" >/dev/null
for i in $(seq 1 60); do
  docker logs asr-smoke 2>&1 | grep -q "dimuat dalam" && { docker logs asr-smoke 2>&1 | grep "dimuat dalam"; docker rm -f asr-smoke >/dev/null; echo "LULUS: model termuat tanpa jaringan"; exit 0; }
  sleep 2
done
docker logs asr-smoke 2>&1 | tail -20; docker rm -f asr-smoke >/dev/null; echo "GAGAL: model tidak termuat dalam 120 dtk (redis tidak tersedia tidak masalah; lihat log di atas)"; exit 1

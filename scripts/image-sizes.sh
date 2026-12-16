#!/usr/bin/env bash
# Mencatat ukuran image lokal ke docs/image-sizes.md (ditambahkan, bukan ditimpa).
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && { set -a; . ./.env; set +a; }
OWNER="${GHCR_OWNER:-OWNER}"; OWNER="${OWNER,,}"; TAG="${TAG:-latest}"
OUT=docs/image-sizes.md
[ -f "$OUT" ] || printf '# Catatan ukuran image\n\n' > "$OUT"
{
  echo "## $(date -u +'%Y-%m-%d %H:%M UTC') (commit $(git rev-parse --short HEAD 2>/dev/null || echo n/a))"
  echo
  echo "| Service | Image | Ukuran (docker images) | Bytes |"
  echo "|---|---|---|---|"
  for s in backend-api asr-service frontend summarizer-service; do
    img="ghcr.io/${OWNER}/dockerlab-${s}:${TAG}"
    human=$(docker image inspect "$img" --format '{{.Size}}' | numfmt --to=iec --suffix=B)
    bytes=$(docker image inspect "$img" --format '{{.Size}}')
    echo "| $s | \`$img\` | $human | $bytes |"
  done
  echo
} | tee -a "$OUT"

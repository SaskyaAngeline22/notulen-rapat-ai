#!/usr/bin/env bash
# Menyiapkan DVC untuk data uji dengan remote LOKAL (direktori/disk eksternal, bukan cloud pihak ketiga).
# Pakai:  DVC_REMOTE=/mnt/d/notulen-dvc-remote ./scripts/dvc-setup.sh
# Jalankan setelah data/test berisi data (lihat docs/data-uji.md). BELUM diuji end-to-end oleh penulis.
set -euo pipefail
cd "$(dirname "$0")/.."
REMOTE="${DVC_REMOTE:-../notulen-dvc-remote}"
[ -d data/test ] || { echo "data/test belum ada; siapkan data uji dulu"; exit 1; }
test -x .venv-eval/bin/pip || python3 -m venv .venv-eval
.venv-eval/bin/pip install -q dvc
DVC=.venv-eval/bin/dvc
[ -d .dvc ] || $DVC init
$DVC remote add -d -f lokal "$REMOTE"
$DVC add data/test
git add .dvc .dvcignore data/test.dvc data/.gitignore 2>/dev/null || git add .dvc .dvcignore data/test.dvc
echo "Selesai. Commit metadata:  git commit -m 'Lacak data uji dengan DVC'"
echo "Kirim data ke remote:      $DVC push      Ambil di mesin lain: $DVC pull"

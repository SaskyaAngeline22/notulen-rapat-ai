# syntax=docker/dockerfile:1

# ---------- Stage 1: builder ----------
FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
WORKDIR /build
COPY requirements.txt .
RUN pip install -r requirements.txt

# ---------- Stage 2: model (bobot Whisper dikunci per revision dan masuk ke image, sesuai proposal) ----------
# Pod tidak butuh internet saat start. Kunci revision: docs/model-card.md (jalankan scripts/pin-model-revisions.py),
# lalu build dengan --build-arg WHISPER_REVISION=<sha>. Default 'main' hanya untuk percobaan lokal.
FROM python:3.12-slim AS model
ARG WHISPER_MODEL=small
ARG WHISPER_REVISION=main
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install huggingface_hub
RUN python - <<'PY'
import os
from huggingface_hub import snapshot_download
m, rev = os.environ["WHISPER_MODEL"], os.environ["WHISPER_REVISION"]
d = f"/opt/models/faster-whisper-{m}"
snapshot_download(f"Systran/faster-whisper-{m}", revision=rev, local_dir=d,
                  allow_patterns=["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"])
open(os.path.join(d, "REVISION"), "w").write(rev + "\n")
PY

# ---------- Stage 3: runtime ----------
FROM python:3.12-slim AS runtime
ARG GIT_SHA=dev
LABEL org.opencontainers.image.source="https://github.com/SaskyaAngeline22/notulen-rapat-ai" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.title="dockerlab-asr-service"

# ffmpeg dari apt. Alternatif lebih ramping untuk eksperimen ukuran image: salin biner statis
# (COPY --from=mwader/static-ffmpeg:<tag> /ffmpeg /usr/local/bin/ffmpeg) dan bandingkan hasilnya.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 app \
 && useradd  --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data/uploads && chown -R app:app /data

# Bobot model ada di dalam image (/opt/models); tidak ada unduhan saat container start.
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    WHISPER_MODEL_DIR=/opt/models HF_HUB_OFFLINE=1
COPY --from=builder /opt/venv /opt/venv
COPY --from=model /opt/models /opt/models
WORKDIR /app
COPY --chown=app:app app ./app

USER 10001:10001
EXPOSE 9100
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=15s --timeout=3s --start-period=120s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9100/healthz', timeout=2)" || exit 1
CMD ["python", "-m", "app.worker"]

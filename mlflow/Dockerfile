# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
RUN pip install mlflow==3.18.1

FROM python:3.12-slim AS runtime
ARG GIT_SHA=dev
LABEL org.opencontainers.image.source="https://github.com/SaskyaAngeline22/notulen-rapat-ai" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.title="dockerlab-mlflow"
RUN groupadd --gid 10001 app \
 && useradd  --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /mlflow && chown app:app /mlflow
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ENV MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false
COPY --from=builder /opt/venv /opt/venv
WORKDIR /mlflow
USER 10001:10001
EXPOSE 5000
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=2)" || exit 1
# Metadata di SQLite, artifact lewat proxy server (klien tidak perlu akses volume). Host yang diizinkan: nama service + localhost.
CMD ["mlflow", "server", "--host", "0.0.0.0", "--port", "5000", \
     "--backend-store-uri", "sqlite:////mlflow/mlflow.db", \
     "--artifacts-destination", "/mlflow/artifacts", \
     "--allowed-hosts", "mlflow:5000,localhost:5000,127.0.0.1:5000", \
     "--workers", "1"]

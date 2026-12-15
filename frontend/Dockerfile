# syntax=docker/dockerfile:1

# ---------- Stage 1: assets (prakompres berkas statis; tidak ikut ke image akhir) ----------
FROM alpine:3.20 AS assets
WORKDIR /site
COPY html/ ./
RUN find . -type f \( -name '*.html' -o -name '*.css' -o -name '*.js' \) -exec gzip -9 -k {} \;

# ---------- Stage 2: runtime (Nginx non-root resmi: UID 101, listen port > 1024) ----------
FROM nginxinc/nginx-unprivileged:1.27-alpine AS runtime
ARG GIT_SHA=dev
LABEL org.opencontainers.image.source="https://github.com/SaskyaAngeline22/notulen-rapat-ai" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.title="dockerlab-frontend"

COPY nginx/default.conf /etc/nginx/conf.d/default.conf
COPY --from=assets /site /usr/share/nginx/html

USER 101
EXPOSE 8080
# Nginx: SIGQUIT = graceful (selesaikan koneksi aktif), SIGTERM = fast shutdown.
STOPSIGNAL SIGQUIT

HEALTHCHECK --interval=10s --timeout=3s --start-period=3s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1

CMD ["nginx", "-g", "daemon off;"]

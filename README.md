# Notulen rapat otomatis: bagian Backend dan Container Engineer (peran 2)

Rekaman rapat diunggah, ditranskripsi (faster-whisper), diringkas (Qwen2.5-1.5B via Ollama), lalu diunduh sebagai notulen Markdown/DOCX.

```
browser -> frontend (Nginx :8080) --/api/--> backend-api (:8000) --> redis <-- asr-service (:9100) --POST /summarize--> summarizer-service (:8001)
              |                                  |                                  |                                       |
        exporter :9113/metrics              /metrics                            /metrics                                /metrics
```

**Bagian peran 2:** `frontend`, `backend-api`, `asr-service`, Dockerfile-nya, `docker-compose.yml`, CI/GHCR, pencatatan ukuran image, dan `/metrics`.
**Bukan bagian peran 2:** `summarizer-service` (peran 1), mlflow, Prometheus/Grafana di Kubernetes, dan manifest (peran 3). `contracts/summarizer-stub` hanyalah contoh yang memenuhi kontrak agar pipeline bisa diuji; ganti dengan milik peran 1.

Kontrak antar-service dan antar-anggota: [`docs/kontrak.md`](docs/kontrak.md). Analisis OS: [`docs/analisis-os.md`](docs/analisis-os.md).

## Menjalankan

```bash
cp .env.example .env            # isi GHCR_OWNER (huruf kecil)
docker compose up --build -d
docker compose logs -f asr-service   # tunggu "model 'small' ... dimuat" (unduhan pertama bisa lama; butuh internet)
open http://localhost:8080
```

Metrik: `curl localhost:8000/metrics` (api), `localhost:9100/metrics` (asr), `localhost:9113/metrics` (frontend), `localhost:8001/metrics` (summarizer).
Opsional: `docker compose --profile monitoring up -d` untuk Prometheus di `:9090`.

## Hardening

- Multi-stage: pip/aset build hanya di stage pertama. Frontend menyajikan aset prakompres dari stage `assets`.
- Non-root (UID 10001; Nginx UID 101), root filesystem `read_only`, `cap_drop: ALL`, `no-new-privileges`. Verifikasi: `docker compose exec backend-api id`.
- Bobot model di volume `models`, bukan di image.
- Limit cgroup per service. Nilai asr-service adalah nilai awal yang harus diukur.

## GHCR dan ukuran image

CI (`.github/workflows/build-push.yml`) membangun dan mendorong empat image (`backend-api`, `asr-service`, `frontend`, `summarizer-stub`) memakai `GITHUB_TOKEN`, lalu menulis ukuran terkompresi dan terurai ke Job Summary dan artifact. Ganti `OWNER` pada label `org.opencontainers.image.source` di Dockerfile dengan `user/repo`. Catatan lokal: `./scripts/image-sizes.sh` menambahkan tabel bertanggal ke `docs/image-sizes.md`.

Manual: `echo $PAT | docker login ghcr.io -u <user> --password-stdin && docker compose push`.

## Eksperimen OS

`scripts/cgroup-test.sh` (batas memori/CPU/PID, OOM, throttling) dan `scripts/signal-test.sh <audio> [requeue|drain]` (graceful shutdown asr-service). Isi kolom "Hasil pengamatan" di `docs/analisis-os.md`.

## Status pengujian dan batasan

- **Sudah diuji (tanpa Docker, dengan Redis tiruan):** validasi unggahan (415/400/413), alur job, ekspor MD dan DOCX, konversi ffmpeg, requeue saat shutdown, metrik API.
- **Belum diuji:** build Dockerfile, compose, konfigurasi Nginx, workflow CI, pemuatan model Whisper nyata, dan integrasi dengan summarizer asli.
- Job yatim di `jobs:processing` setelah SIGKILL belum dipulihkan otomatis. Redis tanpa persistensi. Audio dihapus setelah diproses (`KEEP_AUDIO=true` untuk menyimpan).
- Tag image pihak ketiga (`nginx-unprivileged:1.27-alpine`, `nginx-prometheus-exporter:1.3.0`, `prometheus:v2.55.1`) belum saya verifikasi ke registry; periksa saat build pertama.

# RapatKu AI: notulen rapat otomatis (UAS Sistem Operasi)

Rekaman rapat diunggah, ditranskripsi (faster-whisper), diringkas (Qwen2.5-1.5B via Ollama), lalu diunduh sebagai notulen Markdown/DOCX. Semua model berjalan di infrastruktur sendiri.

```
browser -> frontend (Nginx :8080) --/api/--> backend-api (:8000) --> redis <-- asr-service (:9100) --POST /summarize--> summarizer-service (:8001) --> ollama (:11434)
              |                                  |                                  |                                       |
        exporter :9113/metrics              /metrics                            /metrics                                /metrics
```

## Pembagian peran

| Peran | Anggota | Cakupan di repo |
|---|---|---|
| 1. AI dan MLOps | Aulia | `summarizer-service`, `eval/`, `mlflow/`, `docs/model-card.md`, analisis memori/OOM |
| 2. Backend dan Container | Saskya | `frontend`, `backend-api`, `asr-service`, Dockerfile-nya, `docker-compose.yml`, CI/GHCR, ukuran image, `/metrics`, analisis cgroups dan sinyal |
| 3. Kubernetes dan Resource Management | Raihana | folder `k8s/`, Prometheus/Grafana di cluster, load test, analisis CFS |

`contracts/summarizer-stub` hanyalah contoh yang memenuhi kontrak; compose sekarang memakai `summarizer-service` asli.
Kontrak antar-service: [`docs/kontrak.md`](docs/kontrak.md). Analisis OS: [`docs/analisis-os.md`](docs/analisis-os.md).

## Menjalankan

```bash
cp .env.example .env            # isi GHCR_OWNER dengan username GitHub (huruf kecil)
docker compose up --build -d
docker compose logs -f ollama-pull   # menarik model Qwen sekali (butuh internet); selesai dengan exit 0
docker compose logs -f asr-service   # tunggu "model 'small' ... dimuat" (unduhan pertama bisa lama; butuh internet)
open http://localhost:8080
```

Metrik: `curl localhost:8000/metrics` (api), `localhost:9100/metrics` (asr), `localhost:9113/metrics` (frontend), `localhost:8001/metrics` (summarizer).
Opsional: `docker compose --profile monitoring up -d` untuk Prometheus di `:9090`.

Endpoint operasional:

| Service | Liveness | Readiness |
|---|---|---|
| backend-api | `/healthz` (proses hidup, tanpa cek Redis) | `/readyz` (Redis terjangkau, folder unggahan bisa ditulis) |
| asr-service (:9100) | `/healthz` | `/readyz` (200 setelah model Whisper termuat dan tidak sedang shutdown) |
| frontend | `/healthz` | `/readyz` |
| summarizer-service | `/healthz` | `/readyz` (Redis dan model Ollama tersedia) |

## Batas unggahan

Maksimal 200 MB per file (ditegakkan backend-api dan Nginx) dan 60 menit audio per file (`MAX_AUDIO_MINUTES`, diperiksa asr-service lewat `ffprobe`). Rekaman lebih panjang ditolak dengan status `failed` dan pesan "unggah per bagian". Nilai 0 mematikan batas durasi.

## Hardening

- Multi-stage: pip/aset build hanya di stage pertama. Frontend menyajikan aset prakompres dari stage `assets`.
- Non-root (UID 10001; Nginx UID 101), root filesystem `read_only`, `cap_drop: ALL`, `no-new-privileges`. Verifikasi: `docker compose exec backend-api id`.
- Pengecualian: `ollama` (image resmi, berjalan sebagai root dan menulis ke `/root/.ollama`), `redis`, `prometheus`.
- Bobot Whisper disimpan di volume `models`, bukan di dalam image: image `asr-service` tetap ramping dan model tidak ikut ter-build ulang, dengan konsekuensi unduhan pertama butuh internet saat container start. Ini berbeda dari rencana awal proposal (bobot disertakan saat build).
- Limit cgroup per service. Nilai asr-service dan ollama adalah nilai awal yang harus diukur.

## GHCR dan ukuran image

Workflow `.github/workflows/build-push.yml` membangun lima image (`backend-api`, `asr-service`, `frontend`, `summarizer-service`, `mlflow`), menulis ukurannya ke Job Summary dan artifact, dan mendorongnya ke `ghcr.io/<owner>/dockerlab-<service>` (tag `latest` dan git SHA) hanya pada push ke `main`. Pull request hanya build. Catatan lokal: `./scripts/image-sizes.sh` menambahkan tabel bertanggal ke `docs/image-sizes.md`.

Manual: `echo $PAT | docker login ghcr.io -u <user> --password-stdin && docker compose push` (token butuh scope `write:packages`).

## Eksperimen OS

`scripts/cgroup-test.sh` (batas memori/CPU/PID, OOM, throttling) dan `scripts/signal-test.sh <audio> [requeue|drain]` (graceful shutdown asr-service). Isi kolom "Hasil pengamatan" di `docs/analisis-os.md`.

## Status pengujian dan batasan

- **Sudah diuji (tanpa Docker, dengan Redis sungguhan dan model Whisper tiruan):** validasi unggahan (415/400/413), alur job, ekspor MD dan DOCX, konversi ffmpeg, requeue saat shutdown, metrik API, `/healthz` dan `/readyz` backend-api (termasuk saat Redis mati) dan asr-service, serta penolakan audio di atas batas durasi. `docker compose config` valid.
- **Build image** pernah berhasil (lihat `docs/image-sizes.md`, 9 Des 2026).
- **Belum diuji:** `docker compose up` penuh dengan `ollama` dan `summarizer-service` asli, konfigurasi Nginx (`nginx -t`), eksekusi workflow di GitHub, pemuatan model Whisper nyata, dan push ke GHCR.
- Job yatim di `jobs:processing` setelah SIGKILL belum dipulihkan otomatis. Redis tanpa persistensi. Audio dihapus setelah diproses (`KEEP_AUDIO=true` untuk menyimpan).
- Tag image pihak ketiga (`nginx-unprivileged:1.27-alpine`, `nginx-prometheus-exporter:1.3.0`, `prometheus:v2.55.1`) dan `ollama/ollama:latest` belum diverifikasi ke registry; periksa saat build pertama dan sematkan tag Ollama setelah berhasil.

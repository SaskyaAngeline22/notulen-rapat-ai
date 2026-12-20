# RapatKu AI: notulen rapat otomatis (UAS Sistem Operasi)

Rekam suara langsung di browser atau unggah rekaman rapat. Sistem mentranskripsinya (faster-whisper), meringkasnya (Qwen2.5-1.5B lewat Ollama), lalu menyediakan notulen dalam Markdown atau DOCX. Ringkasan juga bisa dibacakan dengan suara. Semua model AI berjalan di infrastruktur sendiri, tanpa layanan pihak ketiga.

## Fitur

- Rekam suara dari browser (maksimal 60 menit) atau unggah berkas wav, mp3, m4a, ogg, flac, webm, mp4 (maksimal 200 MB).
- Transkrip bertanda waktu, ringkasan, keputusan, dan daftar tugas lengkap dengan penanggung jawab.
- Unduh notulen sebagai Markdown atau Word, salin teks, atau bacakan ringkasan.
- Tahap proses tampil langsung: antre, transkripsi, ringkasan, selesai.

## Arsitektur

```
browser -> frontend (Nginx :8080) --/api/--> backend-api (:8000) --> redis <-- asr-service (:9100)
                                                                                   |
                                                                  POST /summarize  v
                                                          summarizer-service (:8001) --> ollama (:11434)

Metrik Prometheus: frontend lewat exporter :9113, lalu /metrics di backend-api, asr-service, dan summarizer-service.
```

Backend hanya menerima dan memvalidasi unggahan, lalu menaruh job di Redis. `asr-service` mengambil job, mentranskripsi, memanggil `summarizer-service`, dan menyimpan hasilnya kembali ke Redis.

## Pembagian peran

| Peran | Anggota | Cakupan di repo |
|---|---|---|
| 1. AI dan MLOps | Aulia | `summarizer-service`, `eval/`, `mlflow/`, `docs/model-card.md`, analisis memori dan OOM |
| 2. Backend dan Container | Saskya | `frontend`, `backend-api`, `asr-service`, Dockerfile-nya, `docker-compose.yml`, CI/GHCR, ukuran image, `/metrics`, analisis cgroups dan sinyal |
| 3. Kubernetes dan Resource Management | Raihana | folder `k8s/`, Prometheus dan Grafana di cluster, load test, analisis CFS |

Kontrak antar-service ada di [`docs/kontrak.md`](docs/kontrak.md). Analisis OS ada di [`docs/analisis-os.md`](docs/analisis-os.md).

## Menjalankan

Prasyarat: Docker dengan Docker Compose, dan koneksi internet untuk unduhan model pertama kali (Whisper dan Qwen, total sekitar 1,5 GB). Di Windows, pakai Docker Desktop dengan WSL2.

```bash
git clone https://github.com/SaskyaAngeline22/notulen-rapat-ai.git
cd notulen-rapat-ai
cp .env.example .env                 # isi GHCR_OWNER dengan username GitHub (huruf kecil)
docker compose up --build -d
docker compose logs -f ollama-pull   # tunggu model Qwen selesai ditarik ("success", exit 0)
docker compose logs -f asr-service   # tunggu "model 'small' ... dimuat"
```

Buka <http://localhost:8080> di browser. Hentikan dengan `docker compose stop` (data model tetap tersimpan di volume) atau `docker compose down`.

Tombol rekam suara hanya bekerja lewat `localhost` atau HTTPS, karena browser memblokir mikrofon di alamat `http://` biasa. Mode **Unggah berkas** tetap bisa dipakai di mana saja.

### Berbagi link untuk demo (opsional)

Cloudflare Quick Tunnel membuat alamat HTTPS sementara tanpa akun, sehingga orang lain bisa membuka aplikasi dan tombol rekam juga berfungsi:

```bash
cloudflared tunnel --url http://localhost:8080
```

Link hidup selama perintah itu berjalan dan berganti tiap kali dijalankan. Aplikasi belum punya login, dan daftar "Rapat sebelumnya" menampilkan rapat terbaru dari semua pengunjung. Gunakan rekaman contoh, bukan rapat sungguhan, lalu matikan tunnel setelah selesai.

### Metrik dan monitoring

`curl localhost:8000/metrics` (api), `localhost:9100/metrics` (asr), `localhost:9113/metrics` (frontend), `localhost:8001/metrics` (summarizer).
Opsional: `docker compose --profile monitoring up -d` menjalankan Prometheus di `:9090`.

### Endpoint operasional

| Service | Liveness | Readiness |
|---|---|---|
| backend-api | `/healthz` (proses hidup, tanpa cek Redis) | `/readyz` (Redis terjangkau, folder unggahan bisa ditulis) |
| asr-service (`:9100`) | `/healthz` | `/readyz` (200 setelah model Whisper termuat dan tidak sedang shutdown) |
| frontend | `/healthz` | `/readyz` |
| summarizer-service | `/healthz` | `/readyz` (Redis dan model Ollama tersedia) |

## Batas unggahan

Maksimal 200 MB per berkas (ditegakkan backend-api dan Nginx) dan 60 menit audio per berkas (`MAX_AUDIO_MINUTES`, diperiksa asr-service lewat `ffprobe`). Rekaman dari browser berformat webm tanpa header durasi, jadi durasinya diukur ulang dari WAV hasil konversi. Rekaman yang lebih panjang ditolak dengan status `failed` dan pesan "unggah per bagian". Nilai `0` mematikan batas durasi.

## Hardening

- Multi-stage: `pip` dan aset build hanya ada di stage pertama. Frontend menyajikan aset prakompres dari stage `assets`.
- Non-root (UID 10001, Nginx UID 101), root filesystem `read_only`, `cap_drop: ALL`, `no-new-privileges`. Verifikasi: `docker compose exec backend-api id`.
- Pengecualian: `ollama` (image resmi, berjalan sebagai root dan menulis ke `/root/.ollama`), `redis`, dan `prometheus`.
- Bobot Whisper small dimasukkan ke image `asr-service` saat build (sesuai proposal) dengan revision terkunci lewat build-arg `WHISPER_REVISION`; container tidak butuh internet saat start. Bukti: `make smoke-asr` (lulus, model `small` termuat dalam 2,0 detik tanpa jaringan).
- Limit cgroup per service. Nilai `asr-service` sudah diukur lewat eksperimen: `memory.peak` sekitar 1,05 GiB, dan batas CPU 2 sudah cukup (throttling 4% sampai 9%, RTF sekitar 0,5). Rinciannya ada di [`docs/laporan-eksperimen.md`](docs/laporan-eksperimen.md). Nilai `ollama` belum diukur.

## Ukuran image

Diukur 20 Des 2026 (catatan lengkap dan bertanggal di [`docs/image-sizes.md`](docs/image-sizes.md); jalankan `make sizes` untuk angka terbaru).

| Service | Ukuran |
|---|---|
| frontend | 73,7 MB |
| summarizer-service | 224 MB |
| backend-api | 244 MB |
| mlflow | 1,32 GB |
| asr-service | sekitar 2,3 GB (2.315.274.913 byte, atau 2,2 GiB) |

`asr-service` paling besar karena membawa pustaka Python untuk faster-whisper, ffmpeg, dan bobot model Whisper small (naik dari 1,3 GB sebelum bobot dimasukkan ke image).

## GHCR

Workflow `.github/workflows/build-push.yml` membangun lima image (`backend-api`, `asr-service`, `frontend`, `summarizer-service`, `mlflow`), menulis ukurannya ke Job Summary dan artifact, lalu mendorongnya ke `ghcr.io/<owner>/dockerlab-<service>` (tag `latest` dan git SHA) hanya pada push ke `main`. Pull request hanya membangun image. Catatan lokal: `./scripts/image-sizes.sh` (atau `make sizes`) menambahkan tabel bertanggal ke `docs/image-sizes.md`.

Cara manual:

```bash
echo $PAT | docker login ghcr.io -u <user> --password-stdin
docker compose push
```

Token butuh scope `write:packages`.

## Kubernetes dan eksperimen sumber daya

Semua service punya manifest di `k8s/` (Kustomize), HPA, probe, requests/limits, dan monitoring Prometheus/Grafana. Cara pasang: [`k8s/README.md`](k8s/README.md). Urutan kerja, skenario A-E, dan checklist bukti: [`docs/eksperimen.md`](docs/eksperimen.md). Laporan eksperimen: [`docs/laporan-eksperimen.md`](docs/laporan-eksperimen.md). Ringkasan tabel dan grafik hasil: [`docs/hasil-eksperimen/`](docs/hasil-eksperimen/).

Catatan penting untuk node 4 core: dengan request bawaan (2 CPU per replika), replika kedua dari HPA atau skenario E berstatus Pending (*Insufficient cpu* dan *Insufficient memory*). Gunakan overlay `skenario-e-adil` (request 1 CPU / 1536 Mi, limit tetap 2 CPU / 3 Gi, QoS Burstable). Eksperimen memakai audio 1 menit (bukan 5 menit seperti di `docs/eksperimen.md`), skenario D memakai 300 detik dengan 1 pengguna, dan data pilot 300 detik diarsipkan di `hasil-arsip/`.

## Eksperimen OS

- `scripts/cgroup-test.sh`: batas memori, CPU, dan PID, OOM kill, serta throttling.
- `scripts/signal-test.sh <audio> [requeue|drain]`: graceful shutdown `asr-service`.

Hasil pengamatan dicatat di [`docs/analisis-os.md`](docs/analisis-os.md). Catatan: `signal-test.sh` mengubah baris `SHUTDOWN_MODE` di `docker-compose.yml`, jadi kembalikan dengan `git checkout docker-compose.yml` sebelum commit.

## Status pengujian dan batasan

**Sudah diuji di laptop (Docker Desktop, WSL2):**

- `docker compose up --build` penuh: semua service naik, termasuk `ollama` dan `summarizer-service` yang asli.
- Model Whisper `small` termuat dan model Qwen2.5-1.5B berhasil ditarik.
- Konfigurasi Nginx berjalan: halaman utama dan `/readyz` merespons.
- Build image `backend-api`, `asr-service`, `frontend`, dan `summarizer-service` berhasil.
- Uji requeue pada sistem sungguhan: audio 9 menit 37 detik, `docker compose stop asr-service` berakhir dengan exit 0 dalam 19,6 detik, job kembali `queued`, lalu `done` setelah worker dinyalakan lagi.

**Sudah diuji di kind (4 core, RAM 7,8 GiB, WSL2):**

- `make k8s-validate`: ketujuh overlay lolos kubeconform. Workflow `k8s-validate` hijau di GitHub Actions (commit `7fef739`).
- `make smoke-asr`: lulus.
- Skenario A, B, C (1, 2, 4 pengguna, 3 ulangan, 600 detik), D (OOM, 3 ulangan, 300 detik, 1 pengguna), dan E adil (4 pengguna, 3 ulangan). Data mentah di `hasil/`, ringkasan di `docs/hasil-eksperimen/`.
- Evaluasi ASR pada 200 klip FLEURS: WER tiny 0,533, base 0,344, small 0,164 (dicatat di MLflow, rinciannya di `docs/model-card.md`).
- `cgroup-test.sh`, mode `drain`, dan grace period pendek. Hasilnya di `docs/analisis-os.md`.
- Prometheus dan Grafana (kube-prometheus-stack) di kind, termasuk demo HPA.

**Sudah diuji dengan Redis sungguhan dan model Whisper tiruan:** validasi unggahan (415, 400, 413), alur job, ekspor MD dan DOCX, konversi ffmpeg, metrik API, `/healthz` dan `/readyz` (termasuk saat Redis mati), serta penolakan audio di atas batas durasi (termasuk webm tanpa header durasi). Antarmuka diuji di Chrome dengan mikrofon palsu dan API tiruan.

**Belum diuji atau belum dicatat:**

- Evaluasi peringkasan (ROUGE dan action items): data referensi (`data/test/summary/*.json`) belum dibuat.
- Uji Nginx SIGQUIT vs SIGTERM dan perbandingan shell-form (kolomnya di `docs/analisis-os.md` ditandai "tidak diuji").
- Hasil workflow `build-push` dan push ke GHCR (periksa tab Actions dan Packages).
- Profil `monitoring` di Docker Compose (Prometheus `v2.55.1`). Image `ollama/ollama:latest` sebaiknya disematkan ke tag tertentu.

**Batasan yang diketahui:**

- Job yatim di `jobs:processing` setelah SIGKILL belum dipulihkan otomatis (terbukti pada uji grace period 2 detik).
- Redis tanpa persistensi, sehingga antrean dan hasil hilang saat Redis restart.
- Audio dihapus setelah diproses (`KEEP_AUDIO=true` untuk menyimpan).
- Belum ada autentikasi. Notulen tersimpan 24 jam dan terlihat oleh semua pengguna.
- Audio uji eksperimen adalah sambungan klip bacaan FLEURS, bukan rapat sungguhan, sehingga WER tidak mewakili percakapan rapat.

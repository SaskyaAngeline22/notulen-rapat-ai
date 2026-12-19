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
- Bobot Whisper small dimasukkan ke image `asr-service` saat build (sesuai proposal) dengan revision terkunci lewat build-arg `WHISPER_REVISION`; container tidak butuh internet saat start. Bukti: `make smoke-asr`.
- Limit cgroup per service. Nilai `asr-service` dan `ollama` adalah nilai awal yang masih harus diukur.

## Ukuran image

Diukur 16 Des 2026 (rincian di [`docs/image-sizes.md`](docs/image-sizes.md)).

| Service | Ukuran |
|---|---|
| frontend | 71 MB |
| summarizer-service | 214 MB |
| backend-api | 233 MB |
| asr-service | 1,3 GB |

`asr-service` paling besar karena membawa pustaka Python untuk faster-whisper dan ffmpeg. Ukuran di atas diukur sebelum bobot model dibake; jalankan `make sizes` untuk angka terbaru (naik sekitar 0,5 GB).

## GHCR

Workflow `.github/workflows/build-push.yml` membangun lima image (`backend-api`, `asr-service`, `frontend`, `summarizer-service`, `mlflow`), menulis ukurannya ke Job Summary dan artifact, lalu mendorongnya ke `ghcr.io/<owner>/dockerlab-<service>` (tag `latest` dan git SHA) hanya pada push ke `main`. Pull request hanya membangun image. Catatan lokal: `./scripts/image-sizes.sh` (atau `make sizes`) menambahkan tabel bertanggal ke `docs/image-sizes.md`.

Cara manual:

```bash
echo $PAT | docker login ghcr.io -u <user> --password-stdin
docker compose push
```

Token butuh scope `write:packages`.

## Kubernetes dan eksperimen sumber daya

Semua service punya manifest di `k8s/` (Kustomize), HPA, probe, requests/limits, dan monitoring Prometheus/Grafana. Cara pasang: [`k8s/README.md`](k8s/README.md). Urutan kerja, skenario A-E, dan checklist bukti: [`docs/eksperimen.md`](docs/eksperimen.md). Template laporan: [`docs/laporan-eksperimen.md`](docs/laporan-eksperimen.md).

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

**Sudah diuji dengan Redis sungguhan dan model Whisper tiruan:** validasi unggahan (415, 400, 413), alur job, ekspor MD dan DOCX, konversi ffmpeg, metrik API, `/healthz` dan `/readyz` (termasuk saat Redis mati), serta penolakan audio di atas batas durasi (termasuk webm tanpa header durasi). Antarmuka diuji di Chrome dengan mikrofon palsu dan API tiruan.

**Divalidasi tanpa cluster:** semua overlay Kustomize lolos `kubeconform` (`make k8s-validate`, juga di CI), dan `scripts/locustfile.py` serta `scripts/analyze_results.py` diuji terhadap API tiruan.

**Belum diuji atau belum dicatat (butuh perangkat Docker/kind):** build image asr dengan bobot model, `make smoke-asr`, `make kind-up` sampai `make skenario`, seluruh data `hasil/skenario-*`, evaluasi WER/ROUGE, serta:

- Mode `drain`, grace period terlalu pendek, dan `cgroup-test.sh` (kolom hasil di `docs/analisis-os.md` masih kosong).
- Eksekusi workflow di GitHub dan push ke GHCR (periksa tab Actions dan Packages).
- Tag `prometheus:v2.55.1` (profil `monitoring` belum dijalankan). Image `ollama/ollama:latest` sebaiknya disematkan ke tag tertentu.

**Batasan yang diketahui:**

- Job yatim di `jobs:processing` setelah SIGKILL belum dipulihkan otomatis.
- Redis tanpa persistensi, sehingga antrean dan hasil hilang saat Redis restart.
- Audio dihapus setelah diproses (`KEEP_AUDIO=true` untuk menyimpan).
- Belum ada autentikasi. Notulen tersimpan 24 jam dan terlihat oleh semua pengguna.
# Kontrak antar-service dan antar-anggota

Dokumen ini harus disepakati bertiga. Perubahan di sini memengaruhi kode peran 1, image peran 2, dan manifest peran 3.

## Service, port, dan jalur

| Service | Port | Health | Metrik | Catatan |
|---|---|---|---|---|
| frontend (Nginx) | 8080 | `/healthz`, `/readyz` | exporter sidecar `:9113/metrics` (membaca `:8081/stub_status`) | UID 101, STOPSIGNAL SIGQUIT |
| backend-api | 8000 | `/healthz` (liveness), `/readyz` (Redis + folder unggahan) | `/metrics` | UID 10001 |
| asr-service | 9100 (operasional saja) | `/healthz`, `/readyz` (siap setelah model termuat) | `/metrics` | UID 10001, `init: true` di compose |
| summarizer-service | 8001 | `/healthz`, `/readyz` | `/metrics` | dimiliki peran 1; memanggil `ollama:11434`; `contracts/summarizer-stub` hanya contoh |
| ollama | 11434 | `ollama list` | - | LLM Qwen2.5-1.5B; model ditarik sekali oleh `ollama-pull`; volume `ollama` |
| redis | 6379 | `redis-cli ping` | (opsional) | |

Nama Service/DNS harus persis seperti tabel ini (`backend-api`, `asr-service`, `summarizer-service`, `ollama`, `redis`, `frontend`).

## Alur job

```
frontend --POST /api/jobs (multipart)--> backend-api --simpan file di volume /data/uploads--> LPUSH jobs:queue
asr-service --BLMOVE jobs:queue -> jobs:processing--> ffmpeg -> VAD -> faster-whisper
asr-service --POST /summarize--> summarizer-service --HSET hasil--> status=done
```

Status job (`job:{id}`, field `status`): `queued` -> `transcribing` -> `summarizing` -> `done`, atau `failed` (dengan field `error`).
Pemilik transisi: backend-api (`queued`), asr-service (`transcribing`, `summarizing`, `failed`, kembali ke `queued` saat requeue), **summarizer-service (`done`, atau `failed` bila inferensi gagal)**.

## Skema Redis (hash `job:{id}`, TTL 24 jam)

| Field | Ditulis oleh | Isi |
|---|---|---|
| `status`, `filename`, `audio_path`, `size_bytes`, `created_at` | backend-api | metadata unggahan |
| `worker`, `started_at`, `error` | asr-service | pod/container yang memproses; alasan gagal |
| `transcript` (teks), `segments` (JSON `[{start,end,text}]`), `audio_seconds`, `asr_seconds`, `rtf` | asr-service | hasil ASR dan metrik kecepatan |
| `summary` (teks), `decisions` (JSON `["..."]`), `action_items` (JSON `[{"task","owner","due"}]`) | summarizer-service | hasil peringkasan |

Daftar: `jobs:queue` (antre; backend `LPUSH`, worker mengambil dari kanan), `jobs:processing` (sedang diproses; dihapus saat selesai).

## API summarizer-service (kewajiban peran 1)

`POST /summarize` dengan body `{"job_id": "...", "transcript": "..."}` harus membalas **202** segera dan bekerja di latar belakang. Alasannya, peringkasan LLM di CPU bisa memakan waktu lebih lama dari timeout HTTP. Setelah selesai, ia menulis `summary`, `decisions`, `action_items`, lalu `status=done` ke `job:{job_id}`. Jika gagal: `status=failed` dan `error`.
Wajib: `GET /healthz`, `GET /metrics`. Transkrip panjang dipotong per bagian di dalam service ini (tanggung jawab peran 1).

## Variabel lingkungan

`REDIS_URL`, `UPLOAD_DIR=/data/uploads`, `MAX_UPLOAD_MB`, `MAX_AUDIO_MINUTES=60`, `SUMMARIZER_URL`, `OLLAMA_URL`, `OLLAMA_MODEL`, `WHISPER_MODEL`, `WHISPER_MODEL_DIR=/models`, `WHISPER_COMPUTE_TYPE`, `WHISPER_LANGUAGE`, `SHUTDOWN_MODE=requeue|drain`.

## Penyimpanan bersama

Volume `uploads` (`/data/uploads`) harus terpasang di **backend-api dan asr-service**. Volume `models` (`/models`) hanya untuk asr-service.
**Keputusan untuk peran 3:** di Kubernetes, PVC yang dipakai bersama banyak pod di node berbeda butuh `ReadWriteMany`, sedangkan storage class bawaan kind (local-path) hanya `ReadWriteOnce`. Karena HPA menyebar replika asr-service, pilih salah satu: (a) kind satu node, semua pod di node yang sama, (b) pasang NFS/RWX provisioner, atau (c) simpan audio di objek storage atau Redis. Putuskan bersama sebelum menulis manifest.

## Pasangan nilai shutdown (compose vs Kubernetes)

| Service | `stop_grace_period` (compose) | `terminationGracePeriodSeconds` (k8s, minimal) |
|---|---|---|
| frontend | 15 dtk | 15 |
| backend-api | 30 dtk | 30 |
| asr-service | 45 dtk (mode requeue) | 45; mode `drain` harus > job terpanjang |

## Awalan metrik

`http_*` (backend-api, summarizer, frontend via exporter `nginx_*`), `api_*`, `queue_*`, `asr_*`, `summarizer_*`. Proses bawaan `process_*`. Agar dashboard Grafana peran 3 tidak rusak, jangan ganti nama tanpa memberi tahu.

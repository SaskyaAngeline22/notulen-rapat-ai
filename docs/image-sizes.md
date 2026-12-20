# Catatan ukuran image

## 2026-12-16 05:36 UTC (commit c903036)

| Service | Image | Ukuran (docker images) | Bytes |
|---|---|---|---|
| backend-api | `ghcr.io/saskyaangeline22/dockerlab-backend-api:latest` | 233MB | 243654931 |
| asr-service | `ghcr.io/saskyaangeline22/dockerlab-asr-service:latest` | 1.3GB | 1381185789 |
| frontend | `ghcr.io/saskyaangeline22/dockerlab-frontend:latest` | 71MB | 73757723 |
| summarizer-service | `ghcr.io/saskyaangeline22/dockerlab-summarizer-service:latest` | 214MB | 223991748 |


> Catatan: setelah bobot Whisper small dimasukkan ke image asr-service (sesuai proposal), ukurannya naik sekitar 0,5 GB. Jalankan ulang `make sizes` dan catat ukuran barunya.
## 2026-12-20 09:24 UTC (commit efcff82)

| Service | Image | Ukuran (docker images) | Bytes |
|---|---|---|---|
| backend-api | `ghcr.io/saskyaangeline22/dockerlab-backend-api:latest` | 233MB | 243886740 |
| asr-service | `ghcr.io/saskyaangeline22/dockerlab-asr-service:latest` | 2.2GB | 2315274913 |
| frontend | `ghcr.io/saskyaangeline22/dockerlab-frontend:latest` | 71MB | 73757723 |
| summarizer-service | `ghcr.io/saskyaangeline22/dockerlab-summarizer-service:latest` | 214MB | 224214432 |


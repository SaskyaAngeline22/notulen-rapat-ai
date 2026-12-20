# Model card

| | ASR | Peringkas |
|---|---|---|
| Model | Whisper small, varian faster-whisper (CTranslate2), kuantisasi int8 | Qwen2.5-1.5B-Instruct via Ollama (`qwen2.5:1.5b-instruct`) |
| Pembanding | Whisper tiny dan base | (tidak ada) |
| Sumber | OpenAI Whisper (github.com/openai/whisper); konversi `Systran/faster-whisper-small` di Hugging Face | Qwen/Alibaba Cloud (`Qwen/Qwen2.5-1.5B-Instruct`), perpustakaan Ollama |
| Lisensi | MIT | Apache 2.0 |
| Tugas | Speech-to-text bahasa Indonesia | Ringkasan abstraktif, keputusan, action items |
| Dijalankan di | asr-service (CPU, `WHISPER_COMPUTE_TYPE=int8`) | Ollama (CPU) dipanggil summarizer-service |
| Training | Tidak ada (pretrained, tanpa fine-tuning) | Tidak ada |

## Revision yang dikunci

Bobot Whisper dibake ke image saat build: `docker build --build-arg WHISPER_REVISION=<sha> asr-service` (atau set `args` di compose/CI). Tanpa argumen, build memakai `main` dan hanya cocok untuk percobaan. Isi SHA di bawah dari `python scripts/pin-model-revisions.py`.

Isi tabel ini dengan keluaran `python scripts/pin-model-revisions.py` pada hari model diunduh, lalu verifikasi ulang lisensi di halaman model.

| Model | Revision (commit SHA) | Tanggal verifikasi lisensi |
|---|---|---|
| Systran/faster-whisper-small | `536b0662742c02347bc0e980a01041f333bce120` | 19 Desember 2026 |
| Systran/faster-whisper-base | `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66` | 19 Desember 2026 |
| Systran/faster-whisper-tiny | `d90ca5fe260221311c53c58e660288d3deb8d356` | 19 Desember 2026 |
| Qwen/Qwen2.5-1.5B-Instruct | `989aa7980e4cf806f80c7fef2b1adb7bc71aa306` | 19 Desember 2026 |
| Ollama `qwen2.5:1.5b-instruct` | `65ec06548149` | 19 Desember 2026 |

## Konfigurasi terpilih (dicatat di MLflow Model Registry)

Konfigurasi layanan asr-service (sumber: `asr-service/app/worker.py`, `docker-compose.yml`, `k8s/base/kustomization.yaml`):

| Parameter | Nilai |
|---|---|
| Ukuran model | small (revision di tabel atas) |
| compute_type | int8 |
| Bahasa | id |
| Jumlah thread CPU | 4 di Kubernetes (`WHISPER_CPU_THREADS=4`); default library di Docker Compose |
| Beam size | 5 (default `WHISPER_BEAM_SIZE`) |
| VAD | aktif (`vad_filter=True`) |
| `prompt_sha1` peringkas | belum diisi: `eval-summary` belum dijalankan (data referensi ringkasan belum tersedia) |

Alasan memilih small: pada 200 klip FLEURS, WER 0,164 (tiny 0,533, base 0,344), memenuhi target proposal WER <= 20%, dengan RTF 0,514 (<= 1,0). Hasil tercatat di MLflow (run `small-int8-fleurs`, `base-int8-fleurs`, `tiny-int8-fleurs`).

## Keterbatasan yang diketahui

- Akurasi turun pada audio bising, bahasa campuran Indonesia-Inggris, dan pembicara tumpang tindih; tidak ada pemisahan pembicara.
- Qwen 1.5B dapat berhalusinasi atau mengeluarkan JSON tidak valid; parser menoleransi sebagian kasus, sisanya menjadi `status=failed`.
- Metrik dihitung pada data kecil; jangan digeneralisasi.

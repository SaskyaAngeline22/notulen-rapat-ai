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
| Systran/faster-whisper-small | _isi_ | _isi_ |
| Systran/faster-whisper-base | _isi_ | _isi_ |
| Systran/faster-whisper-tiny | _isi_ | _isi_ |
| Qwen/Qwen2.5-1.5B-Instruct | _isi_ | _isi_ |
| Ollama `qwen2.5:1.5b-instruct` | _isi digest dari `docker compose exec ollama ollama list`_ | _isi_ |

## Konfigurasi terpilih (dicatat di MLflow Model Registry)

Isi setelah baseline: ukuran model, compute_type, jumlah thread, beam size, VAD, dan `prompt_sha1` peringkas (dicatat otomatis oleh `eval/eval_summary.py`).

## Keterbatasan yang diketahui

- Akurasi turun pada audio bising, bahasa campuran Indonesia-Inggris, dan pembicara tumpang tindih; tidak ada pemisahan pembicara.
- Qwen 1.5B dapat berhalusinasi atau mengeluarkan JSON tidak valid; parser menoleransi sebagian kasus, sisanya menjadi `status=failed`.
- Metrik dihitung pada data kecil; jangan digeneralisasi.

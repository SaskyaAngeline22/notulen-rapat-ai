# Laporan eksperimen Resource Management (RapatKu AI)

> Isi dari data nyata (`docs/hasil-eksperimen/ringkasan.md`, hasil `make analyze`). Jangan menulis angka yang tidak ada di data.

## 1. Setup
- Perangkat uji: CPU ... core, RAM ... GB, OS ..., Docker ..., kind ..., Kubernetes ..., cgroup v2: ya/tidak
- Image (tag git SHA): ...; model: Whisper small int8 (revision ...), Qwen2.5-1.5B-Instruct
- Audio uji: ... (durasi ...), jumlah ulangan per kondisi: ..., `WHISPER_CPU_THREADS=4`
- Hasil profiling tanpa limit: CPU puncak ..., `memory.peak` ...

## 2. Hasil per hipotesis
### H1: CPU limit dan throttling (skenario A, B, C)
Tabel dan grafik: `docs/hasil-eksperimen/latency_p50.png`, `throttling.png`. Kesimpulan: didukung / tidak didukung, karena ... (bandingkan rasio latency A/B/C dengan rasio proporsional 2x; bukti `nr_throttled`).
### H2: Memory limit dan OOM (skenario D)
Limit yang menyebabkan OOMKilled: ...; batas aman: ...; overhead terhadap `memory.peak`: ...
### H3: HPA (skenario E vs B pada 4 pengguna)
p95/median B vs E; waktu scale-up: ...; apakah replika kedua Pending (kapasitas node)? ...

## 3. Self-healing dan graceful shutdown
Waktu pemulihan pod (n percobaan): ...; perilaku job saat SIGTERM (requeue): ...

## 4. Keterbatasan
Jumlah ulangan, derau antar-run, satu perangkat, audio tunggal, dll.

## 5. Konfigurasi final yang dipilih dan alasannya
requests/limits asr-service: ...; alasan: ...

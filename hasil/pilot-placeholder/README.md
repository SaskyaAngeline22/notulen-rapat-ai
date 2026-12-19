# Data pilot (beban tiruan)

Berkas di folder ini dihasilkan dengan service tiruan (`python:3.12-slim` + skrip CPU burner) pada tahap awal, **bukan** Whisper asli.
Gunakan hanya untuk menunjukkan bahwa alat ukur (cgroup `cpu.stat`, throttling, OOM, HPA, self-healing) bekerja.
Angka final laporan berasal dari `hasil/skenario-*` (dibuat `make skenario`) dan diringkas `make analyze`.

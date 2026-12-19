# Panduan eksperimen dan urutan kerja sampai selesai

Dokumen ini memetakan proposal (bagian 7 sampai 9) ke perintah yang harus dijalankan. Semua angka laporan HARUS berasal dari
data nyata yang dihasilkan perintah di bawah, bukan dari perkiraan.

## 0. Persiapan perangkat uji (hari 4)

1. Perangkat: minimal 4 core / 16 GB RAM (skenario E butuh 5-6 core). Catat spesifikasi di laporan.
2. `make check-cgroup` harus lulus. Di Windows (Docker Desktop + WSL2) cgroup v2 aktif di WSL2 modern; jika tidak, tambahkan `kernelCommandLine = systemd.unified_cgroup_hierarchy=1` di `%UserProfile%\.wslconfig`, lalu `wsl --shutdown`.
3. Pasang: docker, kind, kubectl, helm. `cp .env.example .env` lalu isi.

## 1. Data uji dan evaluasi AI (hari 1-3 dan 11-13, Anggota 1)

```bash
make data-fleurs                       # subset FLEURS Indonesia (CC BY 4.0)
# rekaman rapat nyata (izin peserta, anonim) + transkrip referensi -> data/test/asr/rapat.tsv dan data/test/summary/*.json (lihat docs/data-uji.md)
make dvc-setup DVC_REMOTE=/jalur/disk/kelompok   # lacak data dengan DVC (remote LOKAL; jangan cloud publik)
docker compose up -d mlflow ollama ollama-pull   # MLflow di http://localhost:5000
make eval-asr-compare                  # tiny, base, small -> MLflow
make eval-summary                      # ROUGE + action items
python scripts/pin-model-revisions.py  # isi docs/model-card.md, lalu build image dengan --build-arg WHISPER_REVISION
```

Bandingkan hasil dengan target proposal (WER <= 25% rapat / <= 20% Common Voice, RTF <= 1,0 di 4 core, ROUGE-L >= 0,30, recall action items >= 60%).
Jika target tidak tercapai, laporkan apa adanya dan kalibrasi ulang (proposal mengizinkannya) lengkap dengan alasannya.

## 2. Image dan bukti Docker (hari 11-17, Anggota 2)

```bash
docker compose build --build-arg WHISPER_REVISION=<sha>   # atau atur args di compose
make smoke-asr                         # bukti model termuat TANPA jaringan
make sizes                             # catat ukuran image ke docs/image-sizes.md
make push                              # GHCR; cek tab Actions dan Packages
```

## 3. Cluster dan demo dasar (hari 14-20, Anggota 3)

```bash
make kind-up && make kind-load && make deploy && make monitoring
kubectl -n rapatku get pods                                   # semua Ready
kubectl -n rapatku delete pod -l app=asr-service              # demo self-healing; catat waktu pulih
kubectl -n rapatku get events --sort-by=.lastTimestamp | tail
```

Simpan keluaran demo ke `hasil/self_healing_asr.txt` (waktu pod pengganti Ready, beberapa percobaan).

## 4. Profiling sebelum menetapkan angka (hari 21, Anggota 3 + 1)

Proposal mewajibkan nilai awal dari profiling tanpa limit, bukan perkiraan.

```bash
# longgarkan limit sementara (mis. skenario C tetapi tanpa batas memori), unggah 1 rekaman 5 menit lewat UI, lalu:
kubectl -n rapatku top pod
kubectl -n rapatku exec deploy/asr-service -c asr -- cat /sys/fs/cgroup/memory.peak /sys/fs/cgroup/cpu.stat
```

Catat puncak CPU dan `memory.peak`. Jika `memory.peak` jauh dari 3 GiB, sesuaikan angka di `k8s/overlays/skenario-*/kustomization.yaml`
dan tulis alasannya. Untuk skenario D pilih limit **di bawah** `memory.peak` supaya OOM benar-benar terjadi (contoh proposal 768 MiB).

## 5. Skenario A-E (hari 21-24, Anggota 3 dibantu 1)

Variabel kontrol (sama di semua skenario): satu rekaman audio 5 menit yang sama, `WHISPER_CPU_THREADS=4`, model small int8, memori 3 GiB (kecuali D).
Jalankan **berurutan** karena berbagi satu cluster, minimal 3 ulangan tiap kondisi:

```bash
for s in a b c; do for u in 1 2 4; do make skenario S=$s USERS=$u DURATION=600 RUNS=3 AUDIO=data/test/asr/rapat/rapat-5mnt.wav; done; done
make skenario S=d USERS=1 DURATION=300 RUNS=3 AUDIO=...   # H2: harus ada OOMKilled
make skenario S=b USERS=4 DURATION=600 RUNS=3 AUDIO=...   # pembanding E (tanpa HPA)
make skenario S=e USERS=4 DURATION=600 RUNS=3 AUDIO=...   # H3
make analyze                                               # tabel + grafik di docs/hasil-eksperimen/
```

Durasi harus cukup panjang supaya tiap run menghasilkan >= 20 job selesai (jika tidak, p95/p99 ditandai tidak bermakna oleh `make analyze`).
Dengan RTF sekitar 1 dan audio 5 menit, satu pengguna menyelesaikan sekitar 1 job per 5 menit, jadi pertimbangkan audio lebih pendek (mis. 1 menit) untuk volume sampel yang lebih besar, dan tulis keputusan itu di laporan.

| Skenario | request/limit CPU | memori | Hipotesis |
|---|---|---|---|
| A | 1 / 1 | 3 GiB | H1 (throttling berat) |
| B | 2 / 2 | 3 GiB | H1, pembanding H3 |
| C | 2 / 4 | 3 GiB | H1 (baseline longgar, Burstable) |
| D | 2 / 2 | di bawah puncak (mis. 768 MiB) | H2 (OOMKilled, exit 137) |
| E | 2 / 2 + HPA 1-2 replika | 3 GiB | H3 |

## 6. Analisis tiga konsep OS (hari 25-26)

- **CFS dan throttling (Anggota 3)**: pakai `throttle_ratio` dan `nr_throttled` dari `ringkasan_skenario.csv` (A, B, C) dan hubungkan dengan p95/p99. Jelaskan quota `cpu.max` periode 100 ms dan efek `cpu_threads` (4) yang melebihi quota.
- **Memori dan OOM killer (Anggota 1)**: pakai skenario D (`restarts.txt`: lastReason=OOMKilled, exit 137), `memory.peak`, `docs/analisis-memori-oom.md`.
- **cgroups, proses, sinyal (Anggota 2)**: isi kolom "Hasil pengamatan" di `docs/analisis-os.md` dengan menjalankan `scripts/cgroup-test.sh` dan `scripts/signal-test.sh`; hubungkan dengan QoS (Guaranteed A/B/D/E vs Burstable C), demo self-healing, dan SIGTERM saat pod dihapus (job kembali ke antrean).

## 7. Checklist bukti sebelum laporan dikirim (H-2)

- [ ] `make k8s-validate` dan CI hijau; image ada di GHCR (tab Packages)
- [ ] `make smoke-asr` lulus; ukuran image terbaru di `docs/image-sizes.md`
- [ ] `docs/model-card.md` tanpa `_isi_` (revision dan tanggal lisensi)
- [ ] MLflow: run tiny/base/small + ringkasan; screenshot; Model Registry berisi konfigurasi terpilih
- [ ] Data `hasil/skenario-*` ada; `make analyze` sukses; hipotesis H1-H3 dijawab (didukung / tidak didukung)
- [ ] `docs/analisis-os.md` kolom hasil terisi
- [ ] Demo self-healing dan HPA terekam (screenshot Grafana)
- [ ] `docs/laporan-eksperimen.md` terisi dari data nyata
- [ ] Proposal bagian 2: hapus kalimat "Bukti akan dilengkapi..." dan ganti dengan data final

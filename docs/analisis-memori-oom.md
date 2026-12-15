# Analisis OS: manajemen memori dan OOM killer

Konsep OS 2 di proposal (penanggung jawab: Aulia), dikaitkan dengan Skenario D dan hipotesis H2.

## 1. Konsep

**Memori virtual dan working set.** Proses melihat ruang alamat virtual; kernel hanya menyediakan halaman fisik saat dipakai (demand paging). *Working set* adalah halaman yang aktif dipakai. Untuk asr-service, working set terdiri dari: bobot model Whisper (small int8, sekitar ratusan MB), buffer audio dan tensor antara saat dekode, serta WAV hasil ffmpeg.

**Page cache ikut dihitung.** Di cgroup v2, `memory.current` mencakup memori proses *dan* page cache serta memori kernel. Bobot model yang dibaca dari volume `/models` masuk page cache; sebagian dapat direklamasi (dibuang lalu dibaca ulang) saat memori sempit, tetapi anonymous memory (heap, tensor) tidak.

**`/tmp` bertipe tmpfs.** Di compose, `/tmp` adalah tmpfs, sehingga WAV 16 kHz mono hasil ffmpeg (sekitar 1,9 MB per menit, atau sekitar 115 MB untuk rekaman 60 menit) dihitung ke memori cgroup, bukan disk. Ini kontributor puncak memori yang mudah terlewat.

**Batas dan perilaku saat tercapai.**

| Berkas cgroup v2 | Arti | Saat terlampaui |
|---|---|---|
| `memory.high` | batas lunak (tidak diset Docker secara default) | proses diperlambat dan dipaksa reklamasi |
| `memory.max` (dari `mem_limit` / `limits.memory`) | batas keras | reklamasi dulu; bila gagal, **OOM killer** membunuh proses di cgroup itu |
| `memory.peak` | puncak pemakaian sejak cgroup dibuat | informasi untuk menentukan limit |
| `memory.events` | penghitung `high`, `max`, `oom`, `oom_kill` | bukti kejadian OOM |

**OOM killer.** Saat reklamasi gagal, kernel memilih korban berdasarkan `oom_score` (turunan penggunaan memori dan `oom_score_adj`) di dalam cgroup yang melampaui batas, lalu mengirim **SIGKILL**. Tidak ada kesempatan graceful shutdown, dan exit code menjadi **137** (128 + 9). Pada Docker, `docker inspect -f '{{.State.OOMKilled}}'` membedakan OOM dari `docker stop` yang kehabisan grace period (keduanya exit 137).

**Kaitan dengan Kubernetes (untuk data peran 3).** Kubelet mengatur `oom_score_adj` per kelas QoS: Guaranteed (requests = limits) sangat rendah (-997, paling akhir dibunuh), BestEffort 1000 (pertama), Burstable di antaranya. Limit memori pod menjadi `memory.max` container. Saat container di-OOM, kubelet mencatat `OOMKilled` dan me-restart sesuai `restartPolicy`. Pod yang hanya memakai node-pressure eviction berbeda dari OOM cgroup.

## 2. Hipotesis H2 dan Skenario D

H2 (proposal): limit memori di bawah working set menyebabkan OOMKilled; limit hasil profiling menghilangkan OOM dengan overhead wajar.

**Cara uji:** `./scripts/oom-asr-test.sh <audio> "768m 1g 2g 3g"` menjalankan transkripsi Whisper small pada tiap limit dan mencetak exit code, `OOMKilled`, dan puncak memori pada tahap terakhir yang tercapai (awal, setelah ffmpeg, model dimuat, per 10 segmen, selesai). Ulangi dengan rekaman terpendek dan terpanjang yang diizinkan (60 menit) karena puncak bergantung pada durasi.

### Tabel hasil (isi dari eksperimen)

| Limit | Durasi audio | Exit code | OOMKilled | Puncak (MiB) | Tahap terakhir | Catatan |
|---|---|---|---|---|---|---|
| 768m | | | | | | |
| 1g | | | | | | |
| 2g | | | | | | |
| 3g | | | | | | |

### Pertanyaan yang harus dijawab di laporan

1. Berapa `memory.peak` terendah yang masih sukses, dan berapa margin yang wajar di atasnya? Gunakan angka itu, bukan tebakan, sebagai `requests/limits` untuk Raihana.
2. Pada tahap mana memori melonjak (memuat model, ffmpeg, dekode)?
3. Apa yang terjadi pada job saat OOM? Job tertinggal di `jobs:processing` dengan status `transcribing` (SIGKILL melewati handler requeue). Lihat batasan yang diketahui di `docs/analisis-os.md` bagian 2.6: semantik at-least-once membutuhkan pemulihan job yatim.
4. Bandingkan `process_resident_memory_bytes` (metrik aplikasi) dengan `memory.current` (kernel). Selisihnya adalah page cache dan memori kernel.

## 3. Hubungan dengan konsep lain

- **cgroups (Anggota 2):** `memory.max` berasal dari limit yang sama; data QoS dari Anggota 3.
- **Proses dan sinyal:** OOM killer memakai SIGKILL, sehingga graceful shutdown tidak berlaku. Desain at-least-once tetap diperlukan.

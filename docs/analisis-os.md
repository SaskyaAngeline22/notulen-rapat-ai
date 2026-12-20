# Analisis OS: cgroups, proses, dan sinyal

Container bukan mesin virtual. Container adalah proses Linux biasa yang dibatasi oleh tiga mekanisme kernel:

| Mekanisme | Fungsi | Dipakai di proyek ini |
|---|---|---|
| **namespaces** (pid, net, mnt, uts, ipc) | Membatasi apa yang *terlihat* | PID 1 di dalam container, jaringan compose |
| **cgroups** | Membatasi berapa banyak sumber daya yang *boleh dipakai* | `mem_limit`, `cpus`, `pids_limit` |
| **capabilities / seccomp** | Membatasi apa yang *boleh dilakukan* | `cap_drop: [ALL]`, `no-new-privileges`, user non-root |

---

## 1. cgroups (v2)

### 1.1 Pemetaan opsi Docker ke berkas cgroup

| Opsi compose / `docker run` | Berkas cgroup v2 | Perilaku saat batas tercapai |
|---|---|---|
| `mem_limit: 256m` / `--memory` | `memory.max` | Reclaim, lalu **OOM kill** (SIGKILL, exit 137) |
| `cpus: 0.5` / `--cpus` | `cpu.max` = `50000 100000` (kuota/periode µs) | **Throttling**: proses ditahan sampai periode berikutnya, tidak dimatikan |
| `pids_limit: 100` / `--pids-limit` | `pids.max` | `fork()`/`clone()` gagal dengan `EAGAIN` |

Memori itu **sumber daya tak-terkompresi** (melebihi batas = proses mati), sedangkan CPU **terkompresi** (melebihi batas = melambat). Karena itu limit memori harus ditentukan dengan hati-hati berdasarkan pemakaian puncak nyata, sedangkan limit CPU lebih aman.

### 1.2 Cara melihat

```bash
# Dari dalam container (cgroup namespace membuat container melihat dirinya sebagai root cgroup)
docker compose exec backend-api cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/cpu.max /sys/fs/cgroup/pids.max
# Karena image kita read-only & minimal, alternatifnya:
docker compose exec backend-api python -c "print(open('/sys/fs/cgroup/memory.max').read())"

# Dari host (driver cgroup systemd)
CID=$(docker compose ps -q backend-api)
cat /sys/fs/cgroup/system.slice/docker-$CID.scope/{memory.current,memory.max,memory.events,cpu.stat,pids.current}

# Ringkasan langsung
docker stats --no-stream
```

Berkas yang paling informatif saat investigasi:

- `memory.current` / `memory.peak`: pemakaian saat ini dan puncak.
- `memory.events`: penghitung `high`, `max`, `oom`, `oom_kill`.
- `cpu.stat`: `nr_throttled` dan `throttled_usec` menunjukkan seberapa sering proses ditahan.
- `pids.current` / `pids.events`: jumlah proses/thread dan berapa kali batas ditabrak.

### 1.3 Eksperimen (`scripts/cgroup-test.sh`)

Jalankan skrip, lalu isi tabel hasil pengamatan Anda:

| Uji | Perintah inti | Hasil yang diharapkan | Hasil pengamatan |
|---|---|---|---|
| Batas terlihat | `--memory=64m --cpus=0.5 --pids-limit=20` | `memory.max=67108864`, `cpu.max=50000 100000`, `pids.max=20` | memory.max=67108864, cpu.max=50000 100000, pids.max=20 (sesuai harapan) |
| OOM kill | `bytearray(200 MiB)` pada limit 64 MiB | exit **137**, `OOMKilled=true` | exit 137; docker inspect OOMKilled=false; dmesg: Memory cgroup out of memory, Killed process (python), anon-rss ±64 MiB, constraint=CONSTRAINT_MEMCG |
| CPU throttle | busy-loop 5 dtk pada 0.5 CPU | `nr_throttled` > 0, loop tetap selesai tapi lebih lambat | nr_periods=52, nr_throttled=50, throttled_usec=2493217; loop selesai tetapi tertahan ±2,5 dtk dari 5 dtk |
| PID limit | 40 thread pada `pids.max=20` | `RuntimeError: can't start new thread` | gagal pada thread ke-20: RuntimeError can't start new thread |

**Cara membaca exit code 137:** `128 + 9`, yaitu proses mati karena sinyal 9 (SIGKILL). Penyebabnya bisa OOM killer *atau* `docker stop` yang kehabisan grace period; bedakan lewat `docker inspect -f '{{.State.OOMKilled}}'`.

### 1.4 Implikasi desain di proyek ini

- **asr-service (3 GiB / 2 CPU di compose) adalah nilai awal, bukan hasil pengukuran.** Isi dengan angka nyata dari eksperimen: pemakaian puncak (`memory.peak`) saat model `small` int8 memproses rekaman terpanjang, dan RTF pada tiap nilai `cpus`. Perhatikan bahwa `/tmp` bertipe tmpfs, sehingga WAV hasil ffmpeg ikut dihitung ke memori cgroup, dan page cache bobot model juga ikut dihitung. Angka ini akan dipakai peran 3 sebagai `requests/limits`, dan terkait langsung dengan analisis OOM killer peran 1.
- **`pids_limit`**: melindungi host dari fork bomb atau kebocoran thread.
- **Metrik proses** (`process_resident_memory_bytes`, `process_cpu_seconds_total`) dari `prometheus_client` memberi sudut pandang *dari dalam* proses. Bandingkan dengan `memory.current` (sudut pandang *kernel*). Selisihnya adalah page cache dan memori kernel yang ikut dihitung ke cgroup.

---

## 2. Proses dan sinyal

### 2.1 PID 1 itu istimewa

Di dalam PID namespace, proses pertama adalah **PID 1** (init). Kernel memperlakukannya khusus:

1. **Tidak ada handler = sinyal diabaikan.** Untuk PID 1, SIGTERM/SIGINT yang tidak punya handler eksplisit *tidak* menjalankan aksi default (terminate). Aplikasi yang tidak menangkap SIGTERM akan bertahan hidup sampai di-SIGKILL.
2. **PID 1 bertugas me-reap zombie.** Proses anak yatim diwarisi PID 1; bila ia tidak memanggil `wait()`, zombie menumpuk.
3. Jika PID 1 mati, seluruh PID namespace dihancurkan.

Verifikasi sinyal mana yang ditangkap aplikasi:

```bash
docker compose exec worker python - <<'PY'
mask = int([l for l in open('/proc/1/status') if l.startswith('SigCgt')][0].split()[1], 16)
print([n for n in (2, 15) if mask >> (n-1) & 1], "<- sinyal yang punya handler (2=SIGINT, 15=SIGTERM)")
PY
```

### 2.2 Apa yang terjadi saat `docker stop`

```
docker stop  ->  kirim STOPSIGNAL (SIGTERM) ke PID 1
             ->  tunggu stop_grace_period (default 10 dtk)
             ->  belum keluar?  SIGKILL (tidak bisa ditangkap)  ->  exit 137
```

`docker compose stop`, `down`, `restart`, dan rolling update orkestrator memakai alur yang sama.

### 2.3 Kenapa Dockerfile memakai exec-form

```dockerfile
CMD uvicorn app.main:app          # shell-form  -> PID 1 = /bin/sh -c "uvicorn ..."
CMD ["uvicorn", "app.main:app"]   # exec-form   -> PID 1 = uvicorn
```

Pada shell-form, PID 1 adalah `/bin/sh` yang **tidak meneruskan** SIGTERM ke anaknya. Aplikasi tidak pernah tahu harus berhenti, container baru mati setelah 10 detik oleh SIGKILL (exit 137), dan job yang sedang jalan terputus. Bila perlu skrip entrypoint, akhiri dengan `exec "$@"` agar aplikasi menggantikan shell.

Jika aplikasi memunculkan proses anak, tambahkan `init: true` di compose. Docker menyisipkan **tini** sebagai PID 1 yang meneruskan sinyal dan me-reap zombie. Proyek ini tidak memerlukannya karena tiap service hanya satu proses.

### 2.3b Nginx: sinyal graceful-nya berbeda

Pada Nginx, **SIGQUIT** berarti graceful shutdown (berhenti menerima koneksi baru, menyelesaikan yang aktif), sedangkan **SIGTERM** adalah *fast shutdown*. Karena itu Dockerfile frontend menetapkan `STOPSIGNAL SIGQUIT`. Tanpa itu, `docker stop` dan rolling update akan memotong unggahan audio yang sedang berjalan. Di Kubernetes, `STOPSIGNAL` dari image tidak dipakai oleh kubelet pada runtime tertentu, jadi cek perilakunya (atau gunakan `lifecycle.preStop` yang menjalankan `nginx -s quit`).

### 2.4 Graceful shutdown per service

| Service | Penanganan | `stop_grace_period` |
|---|---|---|
| **frontend** (Nginx) | `STOPSIGNAL SIGQUIT`: koneksi aktif diselesaikan | 15 dtk |
| **backend-api** (uvicorn) | SIGTERM: berhenti menerima koneksi baru, menunggu request in-flight (`--timeout-graceful-shutdown 20`), lalu `lifespan` menutup Redis | 30 dtk (> 20) |
| **asr-service** | SIGTERM hanya mengangkat bendera; perilaku selanjutnya bergantung `SHUTDOWN_MODE` (di bawah) | 45 dtk (requeue) |

**asr-service dan dua strategi shutdown.** Transkripsi satu rekaman bisa memakan menit, jadi "selesaikan job lalu keluar" (seperti worker `sleep` sebelumnya) tidak lagi murah. Pada HPA scale-in, Kubernetes mengirim SIGTERM ke pod yang dipilih, dan job di dalamnya sedang berjalan.

| | `requeue` (default) | `drain` |
|---|---|---|
| Perilaku | berhenti di batas segmen berikutnya, job dikembalikan ke antrean (`RPUSH`, didahulukan), replika lain melanjutkan dari awal | selesaikan job yang berjalan |
| Waktu shutdown | beberapa detik (sampai segmen berikutnya selesai didekode) | sampai `asr_seconds` job tersebut |
| Kerja terbuang | ya (transkripsi parsial dibuang) | tidak ada |
| Syarat grace period | > waktu antar-segmen terburuk, termasuk konversi ffmpeg dan pemuatan VAD (tidak bisa diinterupsi) | > job terpanjang yang diizinkan |
| Cocok untuk | scale-in sering, job panjang | job pendek, scale jarang |

Hal yang perlu dicatat dalam analisis: pemuatan VAD dan konversi ffmpeg terjadi *sebelum* segmen pertama, jadi sinyal yang datang saat itu baru ditanggapi setelahnya. Batas tersebut yang menentukan nilai `stop_grace_period` minimal, dan harus dibuktikan dengan eksperimen, bukan ditebak.

Pilihan desain lain yang penting:

- Handler sinyal hanya set bendera (aman terhadap reentrancy). Pengambilan job memakai `BLMOVE` timeout 2 detik, sehingga bendera dicek paling lambat tiap 2 detik tanpa busy-wait.
- Job dipindah atomik ke `jobs:processing` dan baru dihapus setelah selesai (*ack*). Jika worker mati paksa (SIGKILL/OOM), job tetap ada di daftar itu. Semantiknya **at-least-once**. Pemulihan otomatis job yatim belum diimplementasikan (batasan yang diketahui).
- `init: true` di compose: asr-service memunculkan proses anak (ffmpeg). tini sebagai PID 1 meneruskan sinyal dan me-reap zombie. Konsekuensinya, `/proc/1` adalah tini, bukan Python, jadi cek `SigCgt` harus ke PID Python (`pidof python`). Di Kubernetes tidak ada tini otomatis; gunakan `shareProcessNamespace` atau sisipkan tini di image bila perlu.

### 2.5 Eksperimen sinyal (`scripts/signal-test.sh <audio> [requeue|drain]`)

Butuh rekaman ucapan nyata minimal 1-2 menit (milik peran 1 di data uji). Audio tanpa ucapan akan dilewati VAD terlalu cepat untuk dihentikan.

| Skenario | Cara | Hasil yang diharapkan | Hasil pengamatan |
|---|---|---|---|
| Requeue | `signal-test.sh rapat.wav requeue` | log "dikembalikan ke antrean", exit **0**, status job `queued`; setelah worker naik lagi, job selesai | exit 0, lama stop 19,6 dtk, job kembali `queued` lalu `done` setelah worker dinyalakan (audio TTS 9 mnt 37 dtk) |
| Drain | `signal-test.sh rapat.wav drain` (naikkan grace period > durasi job) | job lanjut sampai `summarizing`/`done`, exit **0**, waktu stop ≈ sisa durasi job | exit 0, lama stop 150,6 dtk, transkripsi tuntas (log: graceful shutdown selesai); job failed karena summarizer tidak dijalankan pada uji ini (batasan RAM) |
| Grace terlalu pendek (drain) | `docker compose stop -t 2 asr-service` | SIGKILL, exit **137**, job tertinggal di `jobs:processing` | exit 137, lama stop 2,4 dtk, job tertinggal di jobs:processing; log berhenti di tengah transkripsi |
| Nginx SIGQUIT vs SIGTERM | unggah file besar, lalu `docker kill -s SIGQUIT` vs `-s SIGTERM` pada `frontend` | SIGQUIT: unggahan tuntas; SIGTERM: terputus | tidak diuji (butuh service frontend) |
| Kontrol negatif shell-form | ubah `CMD` backend-api ke shell-form, build, stop | tidak ada log "SIGTERM diterima", stop ≈ 10 dtk, exit **137** | tidak diuji (butuh build ulang backend-api) |

Exit code yang perlu dikenali: `0` normal, `137` = SIGKILL (128+9), `143` = SIGTERM tidak ditangani (128+15).

### 2.6 Hubungan cgroup dan sinyal

OOM killer mengirim **SIGKILL**, bukan SIGTERM. Aplikasi tidak punya kesempatan graceful shutdown ketika terkena OOM, sehingga desain *at-least-once* dan job idempoten tetap diperlukan walau SIGTERM ditangani dengan baik. Graceful shutdown melindungi dari *deploy dan restart terencana*. Ia tidak melindungi dari kegagalan tak terencana.

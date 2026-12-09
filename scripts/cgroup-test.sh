#!/usr/bin/env bash
# Eksperimen cgroup v2: baca batas dari dalam container, picu OOM kill, dan CPU throttling.
set -uo pipefail
echo "== 1. Batas yang terlihat dari dalam container =="
docker run --rm --memory=64m --cpus=0.5 --pids-limit=20 python:3.12-slim sh -c \
 'for f in memory.max cpu.max pids.max; do printf "%s = " $f; cat /sys/fs/cgroup/$f; done'

echo; echo "== 2. OOM kill: alokasi 200 MiB pada limit 64 MiB =="
docker run --name oom-test --memory=64m --memory-swap=64m python:3.12-slim \
  python -c 'b = bytearray(200*1024*1024); print("tidak seharusnya sampai sini")'
echo "exit code=$? (137 = SIGKILL oleh OOM killer)"
docker inspect -f 'OOMKilled={{.State.OOMKilled}} ExitCode={{.State.ExitCode}}' oom-test; docker rm oom-test >/dev/null

echo; echo "== 3. CPU throttling: busy-loop 5 detik pada limit 0.5 CPU =="
docker run --rm --cpus=0.5 python:3.12-slim sh -c \
 'python -c "import time; t=time.time()
while time.time()-t<5: pass" ; grep -E "nr_periods|nr_throttled|throttled_usec" /sys/fs/cgroup/cpu.stat'

echo; echo "== 4. Batas PID: 40 thread pada pids.max=20 =="
docker run --rm --pids-limit=20 python:3.12-slim python -c '
import threading, time
ok=0
try:
    for _ in range(40):
        threading.Thread(target=time.sleep, args=(2,)).start(); ok+=1
except Exception as e:
    print("gagal pada thread ke", ok+1, "->", type(e).__name__, e)
'

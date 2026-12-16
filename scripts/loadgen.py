import json
import os
import threading
import time
import urllib.request

URL = os.getenv("URL", "http://asr-service:8000/work?units=40&procs=2")
USERS = int(os.getenv("USERS", "4"))
DURATION = int(os.getenv("DURATION", "240"))
SCEN = os.getenv("SCEN", "X")
T0 = time.time()
lock = threading.Lock()


def user(uid):
    while time.time() - T0 < DURATION:
        t = time.time()
        try:
            with urllib.request.urlopen(URL, timeout=180) as r:
                pod = json.loads(r.read()).get("pod", "?")
            ok = 1
        except Exception:
            pod, ok = "ERR", 0
        lat = time.time() - t
        with lock:
            print(f"{SCEN},{uid},{t - T0:.1f},{lat:.2f},{pod},{ok}", flush=True)


threads = [threading.Thread(target=user, args=(i,)) for i in range(USERS)]
for th in threads:
    th.start()
for th in threads:
    th.join()

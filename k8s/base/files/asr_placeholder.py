import json
import os
import signal
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from multiprocessing import Process
from urllib.parse import parse_qs, urlparse

START = time.time()
LOAD = float(os.getenv("MODEL_LOAD_SECONDS", "10"))   # simulasi waktu muat model
PORT = int(os.getenv("PORT", "8000"))
MEM_MB = int(os.getenv("MODEL_MEM_MB", "0"))   # simulasi memori bobot model (0 = nonaktif)


def burn(n):
    x = 0
    for i in range(n):
        x += i * i


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/healthz":
            return self._send(200, {"status": "ok"})
        if u.path == "/readyz":
            ready = time.time() - START >= LOAD
            return self._send(200 if ready else 503, {"ready": ready})
        if u.path == "/work":
            units = int(q.get("units", ["10"])[0])
            procs = int(q.get("procs", ["2"])[0])
            t0 = time.perf_counter()
            ps = [Process(target=burn, args=(units * 1_000_000,)) for _ in range(procs)]
            for p in ps:
                p.start()
            for p in ps:
                p.join()
            return self._send(200, {"units": units, "procs": procs,
                                    "seconds": round(time.perf_counter() - t0, 2),
                                    "pod": os.uname().nodename})
        self._send(404, {"error": "not found"})

    def log_message(self, *args):
        pass


def stop(*_):
    sys.exit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    BALLAST = b"\x01" * (MEM_MB * 1024 * 1024)   # diisi nilai bukan nol agar memori benar-benar terpakai
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()

"""Load test RapatKu AI lewat API sungguhan (bukan beban tiruan): unggah audio, tunggu sampai job selesai.

Pakai (lewat make): make loadtest S=b USERS=4 DURATION=300
Env: HOST (default http://localhost:8080/api), AUDIO_FILE (wajib, audio rapat ~5 menit), POLL_SECONDS (2), JOB_TIMEOUT (900).
Metrik utama dicatat sebagai request bernama "job_selesai" (latency end-to-end: unggah -> status done).
"""
import os
import time

from locust import HttpUser, between, events, task

AUDIO_FILE = os.environ.get("AUDIO_FILE", "")
POLL = float(os.environ.get("POLL_SECONDS", "2"))
JOB_TIMEOUT = float(os.environ.get("JOB_TIMEOUT", "900"))
JOBS_LOG = os.environ.get("JOBS_LOG", "")   # CSV per job: id,status,audio_seconds,asr_seconds,rtf,worker,e2e_seconds


@events.init.add_listener
def _check(environment, **_):
    if not AUDIO_FILE or not os.path.isfile(AUDIO_FILE):
        raise SystemExit(f"AUDIO_FILE tidak ditemukan: '{AUDIO_FILE}'. Contoh: AUDIO_FILE=data/test/asr/rapat/rapat-01.wav")


class Notulis(HttpUser):
    host = os.environ.get("HOST", "http://localhost:8080/api")
    wait_time = between(1, 3)

    def on_start(self):
        with open(AUDIO_FILE, "rb") as f:
            self.audio = f.read()
        self.name_ = os.path.basename(AUDIO_FILE)

    @task
    def satu_rapat(self):
        t0 = time.perf_counter()
        with self.client.post("/jobs", files={"file": (self.name_, self.audio)}, name="POST /jobs", catch_response=True) as r:
            if r.status_code != 202:
                r.failure(f"unggah gagal: {r.status_code}")
                return
            job_id = r.json()["id"]
        status, err, j = "queued", "", {}
        while time.perf_counter() - t0 < JOB_TIMEOUT:
            time.sleep(POLL)
            with self.client.get(f"/jobs/{job_id}", name="GET /jobs/{id}", catch_response=True) as r:
                if r.status_code != 200:
                    r.failure(f"status {r.status_code}")
                    continue
                j = r.json()
                status, err = j.get("status"), j.get("error", "")
            if status in ("done", "failed"):
                break
        dur_ms = (time.perf_counter() - t0) * 1000
        if JOBS_LOG:
            with open(JOBS_LOG, "a") as f:
                f.write(f"{job_id},{status},{j.get('audio_seconds','')},{j.get('asr_seconds','')},{j.get('rtf','')},{j.get('worker','')},{dur_ms/1000:.2f}\n")
        ok = status == "done"
        events.request.fire(request_type="JOB", name="job_selesai", response_time=dur_ms, response_length=0,
                            exception=None if ok else Exception(f"job {job_id} {status}: {err}"), context={})

"""asr-service: worker transkripsi (ffmpeg -> VAD -> faster-whisper) lalu menyerahkan ke summarizer-service.

Graceful shutdown (SIGTERM, mis. dari HPA scale-in atau rolling update) punya dua mode:
  SHUTDOWN_MODE=requeue (default): berhenti di batas segmen berikutnya, kembalikan job ke antrean
                                   agar replika lain melanjutkan. Shutdown cepat, kerja parsial terbuang.
  SHUTDOWN_MODE=drain            : selesaikan job yang berjalan. Tidak ada kerja terbuang, tetapi
                                   stop_grace_period / terminationGracePeriodSeconds harus > job terpanjang.
"""
import json
import logging
import os
import signal
import socket
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import redis
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
SUMMARIZER_URL = os.getenv("SUMMARIZER_URL", "http://summarizer-service:8001")
METRICS_PORT = int(os.getenv("METRICS_PORT", "9100"))
MODEL_SIZE = os.getenv("WHISPER_MODEL", "small")
MODEL_DIR = os.getenv("WHISPER_MODEL_DIR", "/models")
DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
CPU_THREADS = int(os.getenv("WHISPER_CPU_THREADS", "0"))  # 0 = default library
LANGUAGE = os.getenv("WHISPER_LANGUAGE", "id") or None     # kosongkan untuk deteksi otomatis
BEAM_SIZE = int(os.getenv("WHISPER_BEAM_SIZE", "5"))
FFMPEG_TIMEOUT = int(os.getenv("FFMPEG_TIMEOUT_SECONDS", "600"))
MAX_AUDIO_MINUTES = float(os.getenv("MAX_AUDIO_MINUTES", "60"))  # 0 = tanpa batas
SHUTDOWN_MODE = os.getenv("SHUTDOWN_MODE", "requeue")
KEEP_AUDIO = os.getenv("KEEP_AUDIO", "false").lower() == "true"
QUEUE, PROCESSING = "jobs:queue", "jobs:processing"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s asr-service %(message)s")
log = logging.getLogger("asr")

JOBS = Counter("asr_jobs_total", "Job yang selesai ditangani", ["status"])  # done|failed|requeued
AUDIO_SECONDS = Counter("asr_audio_seconds_total", "Total detik audio yang ditranskripsi")
PROC_SECONDS = Histogram("asr_processing_seconds", "Waktu pemrosesan per job",
                         buckets=(5, 15, 30, 60, 120, 300, 600, 1200))
RTF = Histogram("asr_rtf", "Real-time factor (waktu proses / durasi audio)",
                buckets=(0.05, 0.1, 0.2, 0.5, 1, 2, 5))
IN_FLIGHT = Gauge("asr_jobs_in_flight", "Job yang sedang dikerjakan")
MODEL_LOADED = Gauge("asr_model_loaded", "1 jika model Whisper sudah dimuat")
SHUTDOWN = Gauge("asr_shutdown_requested", "1 jika SIGTERM/SIGINT sudah diterima")
SUMMARIZER_ERRORS = Counter("asr_summarizer_errors_total", "Gagal menyerahkan transkrip ke summarizer")

stop = threading.Event()
model_ready = threading.Event()   # diset setelah model Whisper termuat; dipakai /readyz


class Interrupted(Exception):
    """Dilempar di batas segmen saat shutdown dalam mode requeue."""


def handle_signal(signum, _frame):
    log.info("menerima %s (mode=%s): tidak mengambil job baru", signal.Signals(signum).name, SHUTDOWN_MODE)
    SHUTDOWN.set(1)
    stop.set()


def load_model():
    from faster_whisper import WhisperModel
    t0 = time.perf_counter()
    # Utamakan salinan di dalam image (offline, revision terkunci); kalau tidak ada, unduh dari Hugging Face.
    local = os.path.join(MODEL_DIR, f"faster-whisper-{MODEL_SIZE}")
    source = local if os.path.isdir(local) else MODEL_SIZE
    rev_file = os.path.join(local, "REVISION")
    revision = open(rev_file).read().strip() if os.path.isfile(rev_file) else "tidak-diketahui"
    model = WhisperModel(source, device=DEVICE, compute_type=COMPUTE_TYPE,
                         download_root=MODEL_DIR, cpu_threads=CPU_THREADS)
    log.info("model '%s' revision=%s (%s/%s, thread=%s) dimuat dalam %.1f dtk", MODEL_SIZE, revision,
             DEVICE, COMPUTE_TYPE, CPU_THREADS, time.perf_counter() - t0)
    MODEL_LOADED.set(1)
    model_ready.set()
    return model


class OpsHandler(BaseHTTPRequestHandler):
    """Server operasional di METRICS_PORT: /metrics (Prometheus), /healthz (liveness), /readyz (readiness)."""

    def _send(self, code: int, body: bytes, ctype: str = "text/plain; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/metrics":
            self._send(200, generate_latest(), CONTENT_TYPE_LATEST)
        elif path == "/healthz":
            self._send(200, b"ok\n")
        elif path == "/readyz":
            if model_ready.is_set() and not stop.is_set():
                self._send(200, b"ready\n")
            else:
                self._send(503, b"belum siap (model belum dimuat atau sedang shutdown)\n")
        else:
            self._send(404, b"not found\n")

    def log_message(self, *_args):  # diam: Prometheus scrape tiap 5 dtk
        pass


def start_ops_server(port: int) -> None:
    server = ThreadingHTTPServer(("0.0.0.0", port), OpsHandler)
    threading.Thread(target=server.serve_forever, daemon=True, name="ops-http").start()


def probe_duration(src: str) -> float | None:
    """Durasi audio dalam detik lewat ffprobe, atau None bila tidak terbaca (biarkan ffmpeg yang melaporkan error)."""
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", src]
    try:
        out = subprocess.run(cmd, check=True, capture_output=True, timeout=30).stdout.decode().strip()
        return float(out)
    except (subprocess.SubprocessError, ValueError):
        return None


def too_long(seconds: float | None) -> bool:
    return MAX_AUDIO_MINUTES > 0 and seconds is not None and seconds > MAX_AUDIO_MINUTES * 60


def too_long_msg(seconds: float) -> str:
    return f"durasi audio {seconds / 60:.0f} menit melebihi batas {MAX_AUDIO_MINUTES:g} menit; unggah per bagian"


def convert_to_wav(src: str, dst: str) -> None:
    """Konversi ke mono 16 kHz WAV, format yang diharapkan Whisper."""
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
           "-i", src, "-vn", "-ac", "1", "-ar", "16000", "-f", "wav", dst]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=FFMPEG_TIMEOUT)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError("ffmpeg gagal: " + exc.stderr.decode(errors="replace")[-300:]) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"ffmpeg melebihi {FFMPEG_TIMEOUT} dtk") from exc


def transcribe(model, wav_path: str):
    """Mengembalikan (segmen, durasi_audio). Hasil faster-whisper adalah generator: dekode terjadi saat iterasi."""
    segments, info = model.transcribe(wav_path, language=LANGUAGE, vad_filter=True, beam_size=BEAM_SIZE)
    out = []
    for seg in segments:
        out.append({"start": round(seg.start, 2), "end": round(seg.end, 2), "text": seg.text.strip()})
        if stop.is_set() and SHUTDOWN_MODE == "requeue":
            raise Interrupted
    return out, float(info.duration)


def hand_over_to_summarizer(job_id: str, transcript: str) -> None:
    resp = httpx.post(f"{SUMMARIZER_URL}/summarize", json={"job_id": job_id, "transcript": transcript}, timeout=30)
    resp.raise_for_status()  # 202 Accepted: summarizer akan menulis hasil & status akhir ke Redis


def fail(r: redis.Redis, key: str, reason: str) -> None:
    log.error("job gagal: %s", reason)
    r.hset(key, mapping={"status": "failed", "error": reason[:500]})
    JOBS.labels("failed").inc()


def process(r: redis.Redis, model, job_id: str) -> None:
    key = f"job:{job_id}"
    data = r.hgetall(key)
    audio = data.get("audio_path", "")
    requeued = False
    IN_FLIGHT.inc()
    start = time.perf_counter()
    try:
        if not audio or not Path(audio).exists():
            return fail(r, key, "file audio tidak ditemukan (volume tidak dibagi atau sudah dihapus)")
        r.hset(key, mapping={"status": "transcribing", "worker": socket.gethostname(), "started_at": time.time()})
        pre = probe_duration(audio)               # None untuk webm hasil rekaman browser (tanpa header durasi)
        if too_long(pre):
            return fail(r, key, too_long_msg(pre))
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            wav = os.path.join(tmp, "audio.wav")
            convert_to_wav(audio, wav)
            if pre is None:                       # header WAV hasil konversi selalu akurat
                post = probe_duration(wav)
                if too_long(post):
                    return fail(r, key, too_long_msg(post))
            segments, duration = transcribe(model, wav)
        elapsed = time.perf_counter() - start
        text = " ".join(s["text"] for s in segments).strip()
        if not text:
            return fail(r, key, "tidak ada ucapan yang terdeteksi")
        rtf = elapsed / duration if duration > 0 else 0.0
        AUDIO_SECONDS.inc(duration)
        RTF.observe(rtf)
        r.hset(key, mapping={"transcript": text, "segments": json.dumps(segments, ensure_ascii=False),
                             "audio_seconds": round(duration, 2), "asr_seconds": round(elapsed, 2),
                             "rtf": round(rtf, 3), "status": "summarizing"})
        try:
            hand_over_to_summarizer(job_id, text)
        except httpx.HTTPError as exc:
            SUMMARIZER_ERRORS.inc()
            return fail(r, key, f"summarizer-service tidak dapat dihubungi: {exc}")
        JOBS.labels("done").inc()
        log.info("job %s: %.0f dtk audio dalam %.1f dtk (RTF %.2f)", job_id, duration, elapsed, rtf)
    except Interrupted:
        requeued = True
        log.info("job %s dihentikan di batas segmen, dikembalikan ke antrean", job_id)
        pipe = r.pipeline()                      # MULTI/EXEC: pindah atomik
        pipe.hset(key, "status", "queued")
        pipe.lrem(PROCESSING, 1, job_id)
        pipe.rpush(QUEUE, job_id)                # RPUSH = ujung yang diambil BLMOVE berikutnya (didahulukan)
        pipe.execute()
        JOBS.labels("requeued").inc()
    except Exception as exc:  # noqa: BLE001
        log.exception("job %s error", job_id)
        fail(r, key, str(exc))
    finally:
        PROC_SECONDS.observe(time.perf_counter() - start)
        IN_FLIGHT.dec()
        if not requeued:
            r.lrem(PROCESSING, 1, job_id)        # ack
            if audio and not KEEP_AUDIO:
                Path(audio).unlink(missing_ok=True)


def main() -> int:
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    for g in (SHUTDOWN, MODEL_LOADED):
        g.set(0)
    start_ops_server(METRICS_PORT)               # naik lebih dulu agar liveness/metrik hidup selama model dimuat
    r = redis.from_url(REDIS_URL, decode_responses=True)
    log.info("pid=%d, metrics :%d, shutdown_mode=%s", os.getpid(), METRICS_PORT, SHUTDOWN_MODE)
    model = load_model()

    while not stop.is_set():
        try:
            job_id = r.blmove(QUEUE, PROCESSING, timeout=2, src="RIGHT", dest="LEFT")
        except redis.RedisError as exc:
            log.warning("Redis bermasalah: %s", exc)
            stop.wait(2)
            continue
        if job_id:
            log.info("memproses job %s", job_id)
            process(r, model, job_id)
    log.info("graceful shutdown selesai, exit 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

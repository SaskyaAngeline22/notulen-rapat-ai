"""backend-api: validasi unggahan audio, membuat job, menyimpan status/hasil, ekspor notulen."""
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

import redis.asyncio as redis
from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

from .export import to_docx, to_markdown

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "/data/uploads"))
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "200"))
JOB_TTL = int(os.getenv("JOB_TTL_SECONDS", "86400"))
ALLOWED_EXT = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".webm", ".mp4"}
QUEUE, PROCESSING = "jobs:queue", "jobs:processing"
JSON_FIELDS = ("decisions", "action_items", "segments")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s backend-api %(message)s")
log = logging.getLogger("backend-api")

HTTP_REQUESTS = Counter("http_requests_total", "Jumlah request HTTP", ["method", "path", "status"])
HTTP_LATENCY = Histogram("http_request_duration_seconds", "Latensi request HTTP", ["method", "path"])
UPLOADS = Counter("api_uploads_total", "Hasil unggahan", ["result"])
UPLOAD_BYTES = Counter("api_upload_bytes_total", "Total byte audio yang diterima")
EXPORTS = Counter("api_exports_total", "Ekspor notulen", ["format"])
QUEUE_LENGTH = Gauge("queue_length", "Job menunggu di antrean")
QUEUE_PROCESSING = Gauge("queue_processing", "Job sedang diproses")


@asynccontextmanager
async def lifespan(app: FastAPI):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    app.state.redis = redis.from_url(REDIS_URL, decode_responses=True)
    log.info("startup selesai (upload_dir=%s, max=%d MB)", UPLOAD_DIR, MAX_UPLOAD_MB)
    yield
    log.info("SIGTERM diterima, menutup koneksi Redis (graceful shutdown)")
    await app.state.redis.aclose()


app = FastAPI(title="backend-api", lifespan=lifespan)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        HTTP_REQUESTS.labels(request.method, path, str(status)).inc()
        HTTP_LATENCY.labels(request.method, path).observe(time.perf_counter() - start)


def _decode(data: dict, light: bool = False) -> dict:
    out = dict(data)
    for f in JSON_FIELDS:
        if f in out:
            try:
                out[f] = json.loads(out[f])
            except ValueError:
                out[f] = []
    out.pop("audio_path", None)
    if light:
        for f in ("transcript", "segments", "summary", "decisions", "action_items"):
            out.pop(f, None)
    return out


async def _get_job(job_id: str) -> dict:
    data = await app.state.redis.hgetall(f"job:{job_id}")
    if not data:
        raise HTTPException(404, "job tidak ditemukan")
    return {"id": job_id, **data}


@app.get("/healthz")
async def healthz():
    """Liveness: proses hidup. Sengaja tidak memeriksa Redis agar Redis mati tidak memicu restart API."""
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    """Readiness: Redis terjangkau dan folder unggahan bisa ditulis."""
    try:
        await app.state.redis.ping()
    except redis.RedisError:
        return Response('{"status": "redis tidak terjangkau"}', status_code=503, media_type="application/json")
    if not os.access(UPLOAD_DIR, os.W_OK):
        return Response('{"status": "folder unggahan tidak bisa ditulis"}', status_code=503, media_type="application/json")
    return {"status": "ready"}


@app.post("/jobs", status_code=202)
async def create_job(file: UploadFile = File(...)):
    name = Path(file.filename or "").name[:200]
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXT:
        UPLOADS.labels("rejected_type").inc()
        raise HTTPException(415, f"format '{ext or 'tanpa ekstensi'}' tidak didukung; gunakan {', '.join(sorted(ALLOWED_EXT))}")

    job_id = uuid.uuid4().hex[:12]
    dest = UPLOAD_DIR / f"{job_id}{ext}"
    limit, size = MAX_UPLOAD_MB * 1024 * 1024, 0
    try:
        with dest.open("wb") as out:
            while chunk := await file.read(1024 * 1024):  # stream per 1 MiB, tidak memuat seluruh file ke RAM
                size += len(chunk)
                if size > limit:
                    UPLOADS.labels("rejected_size").inc()
                    raise HTTPException(413, f"file melebihi {MAX_UPLOAD_MB} MB")
                out.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    except OSError:
        dest.unlink(missing_ok=True)
        UPLOADS.labels("error").inc()
        raise HTTPException(500, "gagal menyimpan file")
    if size == 0:
        dest.unlink(missing_ok=True)
        UPLOADS.labels("rejected_empty").inc()
        raise HTTPException(400, "file kosong")

    r = app.state.redis
    await r.hset(f"job:{job_id}", mapping={
        "status": "queued", "filename": name, "audio_path": str(dest),
        "size_bytes": size, "created_at": time.time()})
    await r.expire(f"job:{job_id}", JOB_TTL)
    await r.lpush(QUEUE, job_id)
    UPLOADS.labels("accepted").inc()
    UPLOAD_BYTES.inc(size)
    log.info("job %s diterima (%s, %d byte)", job_id, name, size)
    return {"id": job_id, "status": "queued"}


@app.get("/jobs")
async def list_jobs(limit: int = Query(20, ge=1, le=100)):
    r = app.state.redis
    jobs = []
    async for key in r.scan_iter("job:*", count=100):
        data = await r.hgetall(key)
        if data:
            jobs.append(_decode({"id": key.split(":", 1)[1], **data}, light=True))
    jobs.sort(key=lambda j: float(j.get("created_at", 0)), reverse=True)
    return jobs[:limit]


@app.get("/jobs/{job_id}")
async def get_job(job_id: str):
    return _decode(await _get_job(job_id))


@app.get("/jobs/{job_id}/export")
async def export_job(job_id: str, format: str = Query("md", pattern="^(md|docx)$")):
    job = _decode(await _get_job(job_id))
    if job.get("status") != "done":
        raise HTTPException(409, f"notulen belum siap (status: {job.get('status')})")
    EXPORTS.labels(format).inc()
    base = Path(job.get("filename", job_id)).stem or job_id
    disp = f"attachment; filename=\"notulen.{format}\"; filename*=UTF-8''{quote(f'notulen-{base}.{format}')}"
    if format == "md":
        return Response(to_markdown(job), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": disp})
    return Response(to_docx(job),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": disp})


@app.get("/metrics", include_in_schema=False)
async def metrics():
    r = app.state.redis
    QUEUE_LENGTH.set(await r.llen(QUEUE))
    QUEUE_PROCESSING.set(await r.llen(PROCESSING))
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

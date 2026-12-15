"""summarizer-service: menerima transkrip, meringkas dengan Qwen2.5-1.5B via Ollama, menulis hasil ke Redis.
Memenuhi kontrak docs/kontrak.md: POST /summarize -> 202, hasil + status=done (atau failed) ke job:{id}."""
import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager

import httpx
import redis.asyncio as redis
from fastapi import BackgroundTasks, FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel

from . import llm

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
MAX_PARALLEL = int(os.getenv("MAX_PARALLEL_JOBS", "1"))   # LLM di CPU: satu job pada satu waktu

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s summarizer-service %(message)s")
log = logging.getLogger("summarizer")

HTTP_REQUESTS = Counter("http_requests_total", "Jumlah request HTTP", ["method", "path", "status"])
HTTP_LATENCY = Histogram("http_request_duration_seconds", "Latensi request HTTP", ["method", "path"])
JOBS = Counter("summarizer_jobs_total", "Job diringkas", ["status"])
DURATION = Histogram("summarizer_duration_seconds", "Waktu peringkasan per job",
                     buckets=(5, 15, 30, 60, 120, 300, 600, 1200))
CHUNKS = Histogram("summarizer_chunks", "Jumlah bagian transkrip per job", buckets=(1, 2, 3, 5, 8, 13, 21))
IN_FLIGHT = Gauge("summarizer_jobs_in_flight", "Job sedang diringkas atau menunggu giliran")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = redis.from_url(REDIS_URL, decode_responses=True)
    app.state.http = httpx.AsyncClient()
    app.state.sem = asyncio.Semaphore(MAX_PARALLEL)
    log.info("startup selesai (model=%s, ollama=%s)", llm.OLLAMA_MODEL, llm.OLLAMA_URL)
    yield
    log.info("SIGTERM diterima, menutup koneksi")
    await app.state.http.aclose()
    await app.state.redis.aclose()


app = FastAPI(title="summarizer-service", lifespan=lifespan)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start, status = time.perf_counter(), 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        HTTP_REQUESTS.labels(request.method, path, str(status)).inc()
        HTTP_LATENCY.labels(request.method, path).observe(time.perf_counter() - start)


class SummarizeIn(BaseModel):
    job_id: str
    transcript: str


async def _work(job_id: str, transcript: str) -> None:
    key, r = f"job:{job_id}", app.state.redis
    IN_FLIGHT.inc()
    start = time.perf_counter()
    try:
        async with app.state.sem:
            result, n = await llm.summarize(app.state.http, transcript)
        await r.hset(key, mapping={
            "summary": result["summary"],
            "decisions": json.dumps(result["decisions"], ensure_ascii=False),
            "action_items": json.dumps(result["action_items"], ensure_ascii=False),
            "status": "done"})
        CHUNKS.observe(n)
        JOBS.labels("done").inc()
        log.info("job %s diringkas (%d bagian, %.1f dtk)", job_id, n, time.perf_counter() - start)
    except Exception as exc:  # noqa: BLE001
        log.exception("job %s gagal diringkas", job_id)
        await r.hset(key, mapping={"status": "failed", "error": f"summarizer: {exc}"[:500]})
        JOBS.labels("failed").inc()
    finally:
        DURATION.observe(time.perf_counter() - start)
        IN_FLIGHT.dec()


@app.post("/summarize", status_code=202)
async def summarize(body: SummarizeIn, tasks: BackgroundTasks):
    tasks.add_task(_work, body.job_id, body.transcript)
    return {"job_id": body.job_id, "status": "accepted"}


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    await app.state.redis.ping()
    r = await app.state.http.get(f"{llm.OLLAMA_URL}/api/tags", timeout=3)
    r.raise_for_status()
    if not any(m.get("name", "").startswith(llm.OLLAMA_MODEL.split(":")[0]) for m in r.json().get("models", [])):
        return Response(json.dumps({"status": "model belum tersedia"}), status_code=503, media_type="application/json")
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

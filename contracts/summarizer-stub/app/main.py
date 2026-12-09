"""STUB summarizer-service: hanya memenuhi KONTRAK agar pipeline bisa diuji end-to-end.
Ganti dengan summarizer-service asli (Ollama + Qwen2.5-1.5B) buatan peran 1."""
import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import BackgroundTasks, FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s summarizer-stub %(message)s")
log = logging.getLogger("summarizer")

HTTP_REQUESTS = Counter("http_requests_total", "Jumlah request HTTP", ["method", "path", "status"])
HTTP_LATENCY = Histogram("http_request_duration_seconds", "Latensi request HTTP", ["method", "path"])
SUMMARIES = Counter("summarizer_jobs_total", "Job diringkas", ["status"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = redis.from_url(REDIS_URL, decode_responses=True)
    yield
    await app.state.redis.aclose()


app = FastAPI(title="summarizer-stub", lifespan=lifespan)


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


async def _work(r, job_id: str, transcript: str) -> None:
    await asyncio.sleep(2)  # simulasi inferensi LLM
    import json
    await r.hset(f"job:{job_id}", mapping={
        "summary": "[STUB] " + transcript[:300],
        "decisions": json.dumps(["[STUB] contoh keputusan"], ensure_ascii=False),
        "action_items": json.dumps([{"task": "[STUB] contoh tugas", "owner": "Tim", "due": "-"}], ensure_ascii=False),
        "status": "done"})
    SUMMARIES.labels("done").inc()
    log.info("job %s diringkas (stub)", job_id)


@app.post("/summarize", status_code=202)
async def summarize(body: SummarizeIn, tasks: BackgroundTasks):
    tasks.add_task(_work, app.state.redis, body.job_id, body.transcript)
    return {"job_id": body.job_id, "status": "accepted"}


@app.get("/healthz")
async def healthz():
    await app.state.redis.ping()
    return {"status": "ok"}


@app.get("/metrics", include_in_schema=False)
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

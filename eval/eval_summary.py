"""Evaluasi peringkas (Qwen2.5-1.5B via Ollama): ROUGE-1/2/L, precision/recall action items, latensi.

Data: data/test/summary/*.json dengan bentuk
  {"id": "rapat-01", "transcript": "...", "reference_summary": "...",
   "reference_action_items": [{"task": "...", "owner": "...", "due": "..."}]}
Hasil prediksi disimpan sebagai artifact (predictions.jsonl) untuk pemeriksaan manual kesalahan fakta.
Butuh Ollama terjangkau di OLLAMA_URL (default http://localhost:11434) dan model sudah ditarik.
"""
import argparse
import asyncio
import hashlib
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

import httpx
import mlflow

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(ROOT / "summarizer-service"))
os.environ.setdefault("OLLAMA_URL", "http://localhost:11434")
import metrics  # noqa: E402
from _mlflow import start  # noqa: E402
from app import llm  # noqa: E402


async def run(files: list[Path], limit: int):
    out = []
    async with httpx.AsyncClient() as client:
        for f in files[:limit] if limit else files:
            d = json.loads(f.read_text(encoding="utf-8"))
            t = time.perf_counter()
            pred, n_chunks = await llm.summarize(client, d["transcript"])
            out.append({"id": d.get("id", f.stem), "latency": time.perf_counter() - t, "chunks": n_chunks,
                        "pred": pred, "ref": d})
            print(f"{out[-1]['id']}: {out[-1]['latency']:.1f} dtk, {n_chunks} bagian")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data/test/summary"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--run-name", default=None)
    a = ap.parse_args()

    files = sorted(Path(a.data).glob("*.json"))
    if not files:
        print(f"tidak ada *.json di {a.data}", file=sys.stderr)
        return 1
    results = asyncio.run(run(files, a.limit))

    r1, r2, rl, lat, matched, n_pred, n_ref = [], [], [], [], 0, 0, 0
    for r in results:
        ref_sum, hyp_sum = r["ref"].get("reference_summary", ""), r["pred"]["summary"]
        r1.append(metrics.rouge_n(ref_sum, hyp_sum, 1)[2])
        r2.append(metrics.rouge_n(ref_sum, hyp_sum, 2)[2])
        rl.append(metrics.rouge_l(ref_sum, hyp_sum)[2])
        lat.append(r["latency"])
        m, p, rf = metrics.match_action_items(r["pred"]["action_items"], r["ref"].get("reference_action_items", []))
        matched, n_pred, n_ref = matched + m, n_pred + p, n_ref + rf
    prec, rec, f1 = metrics.precision_recall(matched, n_pred, n_ref)
    res = {"rouge1_f": statistics.mean(r1), "rouge2_f": statistics.mean(r2), "rougeL_f": statistics.mean(rl),
           "action_precision": prec, "action_recall": rec, "action_f1": f1,
           "latency_mean_seconds": statistics.mean(lat), "n_docs": len(results)}

    prompts = "\n\n=====\n\n".join([llm.SYSTEM, llm.PART_PROMPT, llm.MERGE_PROMPT])
    with start("summary-eval", a.run_name or f"{llm.OLLAMA_MODEL}-{time.strftime('%m%d-%H%M')}"):
        mlflow.log_params({"model": llm.OLLAMA_MODEL, "chunk_chars": llm.CHUNK_CHARS, "temperature": llm.TEMPERATURE,
                           "num_ctx": llm.NUM_CTX, "num_predict": llm.NUM_PREDICT,
                           "prompt_sha1": hashlib.sha1(prompts.encode()).hexdigest()[:10]})
        mlflow.log_metrics(res)
        mlflow.log_text(prompts, "prompt.txt")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "predictions.jsonl"
            p.write_text("\n".join(json.dumps({"id": r["id"], "pred": r["pred"],
                         "reference_summary": r["ref"].get("reference_summary"),
                         "reference_action_items": r["ref"].get("reference_action_items")},
                         ensure_ascii=False) for r in results), encoding="utf-8")
            mlflow.log_artifact(str(p))
    print({k: round(v, 4) for k, v in res.items()})
    print("Periksa predictions.jsonl secara manual untuk kesalahan fakta (halusinasi).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

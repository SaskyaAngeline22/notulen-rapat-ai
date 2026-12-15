"""Logika peringkasan: pemotongan transkrip, prompt terstruktur, panggilan Ollama, parsing JSON defensif."""
import json
import os
import re

import httpx

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b-instruct")
CHUNK_CHARS = int(os.getenv("CHUNK_CHARS", "3500"))
NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "4096"))
NUM_PREDICT = int(os.getenv("OLLAMA_NUM_PREDICT", "512"))
TEMPERATURE = float(os.getenv("OLLAMA_TEMPERATURE", "0.2"))
LLM_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "600"))

SYSTEM = (
    "Kamu asisten notulen rapat berbahasa Indonesia. Gunakan HANYA informasi dari transkrip. "
    "Jangan mengarang keputusan, nama, atau tenggat. Jika tidak disebut, kosongkan."
)

PART_PROMPT = """Berikut bagian transkrip rapat:

\"\"\"{text}\"\"\"

Balas HANYA dengan JSON valid berbentuk:
{{"summary": "ringkasan 2-4 kalimat",
  "decisions": ["keputusan yang disepakati"],
  "action_items": [{{"task": "tugas", "owner": "penanggung jawab atau null", "due": "tenggat atau null"}}]}}"""

MERGE_PROMPT = """Berikut ringkasan beberapa bagian dari satu rapat:

{parts}

Tulis satu ringkasan rapat utuh (3-6 kalimat, bahasa Indonesia). Balas HANYA dengan JSON: {{"summary": "..."}}"""


def split_chunks(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Potong di batas kalimat/spasi agar tiap bagian <= size karakter."""
    text = " ".join(text.split())
    if len(text) <= size:
        return [text] if text else []
    chunks, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", text):
        while len(sent) > size:                      # kalimat tunggal terlalu panjang
            cut = sent.rfind(" ", 0, size)
            cut = cut if cut > 0 else size
            if cur:
                chunks.append(cur); cur = ""
            chunks.append(sent[:cut]); sent = sent[cut:].lstrip()
        if len(cur) + len(sent) + 1 > size and cur:
            chunks.append(cur); cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def parse_json(raw: str) -> dict:
    """Parse JSON dari keluaran model; toleran terhadap pagar kode dan teks di sekitarnya."""
    raw = (raw or "").strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    for cand in (raw, (re.search(r"\{.*\}", raw, re.S) or [None])[0] if re.search(r"\{.*\}", raw, re.S) else None):
        if not cand:
            continue
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
    return {}


def _norm_item(it) -> dict | None:
    if isinstance(it, str):
        it = {"task": it}
    if not isinstance(it, dict):
        return None
    task = str(it.get("task") or "").strip()
    if not task:
        return None
    clean = lambda v: (str(v).strip() or None) if v not in (None, "", "null", "-") else None
    return {"task": task, "owner": clean(it.get("owner")), "due": clean(it.get("due"))}


def normalize(obj: dict) -> dict:
    decisions = [str(d).strip() for d in (obj.get("decisions") or []) if str(d).strip()] if isinstance(obj.get("decisions"), list) else []
    items = [i for i in map(_norm_item, obj.get("action_items") or []) if i] if isinstance(obj.get("action_items"), list) else []
    return {"summary": str(obj.get("summary") or "").strip(), "decisions": decisions, "action_items": items}


def dedupe(seq: list, key=lambda x: x) -> list:
    seen, out = set(), []
    for x in seq:
        k = str(key(x)).lower().strip()
        if k and k not in seen:
            seen.add(k); out.append(x)
    return out


async def chat(client: httpx.AsyncClient, prompt: str) -> str:
    resp = await client.post(f"{OLLAMA_URL}/api/chat", timeout=LLM_TIMEOUT, json={
        "model": OLLAMA_MODEL, "stream": False, "format": "json",
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        "options": {"temperature": TEMPERATURE, "num_ctx": NUM_CTX, "num_predict": NUM_PREDICT},
    })
    resp.raise_for_status()
    return resp.json()["message"]["content"]


async def summarize(client: httpx.AsyncClient, transcript: str) -> tuple[dict, int]:
    """Mengembalikan (hasil, jumlah_bagian). Map per bagian, lalu gabungkan."""
    chunks = split_chunks(transcript)
    if not chunks:
        raise ValueError("transkrip kosong")
    parts = [normalize(parse_json(await chat(client, PART_PROMPT.format(text=c)))) for c in chunks]
    decisions = dedupe([d for p in parts for d in p["decisions"]])
    items = dedupe([i for p in parts for i in p["action_items"]], key=lambda i: i["task"])
    summaries = [p["summary"] for p in parts if p["summary"]]
    if len(summaries) > 1:
        merged = parse_json(await chat(client, MERGE_PROMPT.format(parts="\n".join(f"- {s}" for s in summaries))))
        summary = str(merged.get("summary") or "").strip() or " ".join(summaries)
    else:
        summary = summaries[0] if summaries else ""
    if not summary:
        raise ValueError("model tidak menghasilkan ringkasan yang dapat diparse")
    return {"summary": summary, "decisions": decisions, "action_items": items}, len(chunks)

"""Uji tanpa model/Ollama: python tests/test_eval.py"""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval"))
import metrics as m  # noqa: E402

assert m.wer("saya makan nasi", "saya makan nasi") == 0
assert abs(m.wer("saya makan nasi goreng", "saya makan nasi") - 0.25) < 1e-9
assert m.wer("Halo, Dunia!", "halo dunia") == 0                     # normalisasi
assert m.cer("abc", "abd") == 1 / 3
assert m.wer("", "") == 0 and m.wer("", "x") == 1
assert abs(m.corpus_rate([("a b c d", "a b c d"), ("a b", "a")]) - 1 / 6) < 1e-9
assert m.rouge_n("a b c d", "a b c d", 1)[2] == 1
assert abs(m.rouge_n("a b c d", "a b x d", 2)[1] - 1 / 3) < 1e-9
assert m.rouge_l("a b c d", "a c d")[1] == 0.75
pred = [{"task": "Siapkan slide presentasi"}, {"task": "Hubungi vendor catering"}, {"task": "tugas ngarang"}]
ref = [{"task": "menyiapkan slide presentasi"}, {"task": "Hubungi vendor catering besok"}]
mt, p, r = m.match_action_items(pred, ref)
assert (mt, p, r) == (2, 3, 2), (mt, p, r)
print("metrik OK")

# eval_summary end-to-end dengan Ollama tiruan + MLflow file store
tmp = tempfile.mkdtemp()
os.environ["MLFLOW_TRACKING_URI"] = f"file://{tmp}/mlruns"
os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"   # hanya untuk uji lokal; produksi memakai server MLflow
(Path(tmp) / "d").mkdir()
(Path(tmp) / "d" / "r1.json").write_text(json.dumps({
    "id": "r1", "transcript": "Kita sepakat rapat lanjut Senin. Ani menyiapkan slide.",
    "reference_summary": "Rapat sepakat lanjut Senin dan Ani menyiapkan slide.",
    "reference_action_items": [{"task": "Ani menyiapkan slide"}]}), encoding="utf-8")
sys.path.insert(0, str(ROOT / "summarizer-service"))
os.environ["OLLAMA_URL"] = "http://fake"
import eval_summary  # noqa: E402
from app import llm  # noqa: E402


async def fake_chat(client, prompt):
    return json.dumps({"summary": "Rapat lanjut Senin dan Ani menyiapkan slide.",
                       "decisions": ["Rapat lanjut Senin"], "action_items": [{"task": "Ani menyiapkan slide", "owner": "Ani"}]})
llm.chat = fake_chat
sys.argv = ["x", "--data", str(Path(tmp) / "d")]
assert eval_summary.main() == 0
print("eval_summary + MLflow OK")

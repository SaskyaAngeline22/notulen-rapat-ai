"""Metrik evaluasi tanpa dependensi berat: WER, CER, ROUGE-1/2/L, dan precision/recall action items.
Tokenisasi sederhana (huruf kecil, tanda baca dibuang, dipisah spasi) agar cocok untuk bahasa Indonesia."""
import re
import unicodedata
from collections import Counter


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def edit_distance(a: list, b: list) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def wer(ref: str, hyp: str) -> float:
    r, h = normalize(ref).split(), normalize(hyp).split()
    if not r:
        return 0.0 if not h else 1.0
    return edit_distance(r, h) / len(r)


def cer(ref: str, hyp: str) -> float:
    r, h = list(normalize(ref)), list(normalize(hyp))
    if not r:
        return 0.0 if not h else 1.0
    return edit_distance(r, h) / len(r)


def corpus_rate(pairs: list[tuple[str, str]], unit: str = "word") -> float:
    """WER/CER tingkat korpus: total edit / total panjang referensi (bukan rata-rata per ujaran)."""
    edits = total = 0
    for ref, hyp in pairs:
        r, h = (normalize(ref).split(), normalize(hyp).split()) if unit == "word" else (list(normalize(ref)), list(normalize(hyp)))
        edits += edit_distance(r, h)
        total += len(r)
    return edits / total if total else 0.0


def _prf(overlap: int, n_ref: int, n_hyp: int) -> tuple[float, float, float]:
    p = overlap / n_hyp if n_hyp else 0.0
    r = overlap / n_ref if n_ref else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def rouge_n(ref: str, hyp: str, n: int) -> tuple[float, float, float]:
    def grams(t):
        w = normalize(t).split()
        return Counter(tuple(w[i:i + n]) for i in range(len(w) - n + 1))
    gr, gh = grams(ref), grams(hyp)
    return _prf(sum((gr & gh).values()), sum(gr.values()), sum(gh.values()))


def _lcs(a: list, b: list) -> int:
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b, 1):
            cur.append(prev[j - 1] + 1 if x == y else max(prev[j], cur[j - 1]))
        prev = cur
    return prev[-1]


def rouge_l(ref: str, hyp: str) -> tuple[float, float, float]:
    r, h = normalize(ref).split(), normalize(hyp).split()
    return _prf(_lcs(r, h), len(r), len(h))


def _sim(a: str, b: str) -> float:
    sa, sb = set(normalize(a).split()), set(normalize(b).split())
    return len(sa & sb) / len(sa | sb) if sa | sb else 0.0


def match_action_items(pred: list[dict], ref: list[dict], threshold: float = 0.4) -> tuple[int, int, int]:
    """Pencocokan satu-satu greedy berdasarkan kemiripan kata (Jaccard) pada teks tugas.
    Mengembalikan (cocok, jumlah_prediksi, jumlah_referensi)."""
    used, matched = set(), 0
    for p in pred:
        best, best_j = 0.0, None
        for j, r in enumerate(ref):
            if j in used:
                continue
            s = _sim(p.get("task", ""), r.get("task", ""))
            if s > best:
                best, best_j = s, j
        if best_j is not None and best >= threshold:
            used.add(best_j)
            matched += 1
    return matched, len(pred), len(ref)


def precision_recall(matched: int, n_pred: int, n_ref: int) -> tuple[float, float, float]:
    return _prf(matched, n_ref, n_pred)

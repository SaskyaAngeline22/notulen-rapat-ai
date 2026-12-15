"""Evaluasi ASR faster-whisper: WER, CER, RTF; hasil dicatat ke MLflow.

Manifest TSV (tanpa header), kolom: <path_audio>\t<transkrip_referensi>. Path relatif terhadap folder manifest.
Contoh:  python eval/eval_asr.py --manifest data/test/asr/commonvoice.tsv --model small --tag commonvoice
"""
import argparse
import csv
import os
import sys
import tempfile
import time
from pathlib import Path

import mlflow

sys.path.insert(0, str(Path(__file__).parent))
import metrics  # noqa: E402
from _mlflow import start  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--model", default="small", help="tiny | base | small")
    ap.add_argument("--compute-type", default="int8")
    ap.add_argument("--threads", type=int, default=0, help="0 = default library")
    ap.add_argument("--beam-size", type=int, default=5)
    ap.add_argument("--language", default="id")
    ap.add_argument("--no-vad", action="store_true")
    ap.add_argument("--model-dir", default=os.getenv("WHISPER_MODEL_DIR", "models"))
    ap.add_argument("--tag", default="uji", help="nama kumpulan data, mis. commonvoice | rapat")
    ap.add_argument("--cpus", default="", help="batas CPU saat uji (hanya dicatat sebagai parameter)")
    ap.add_argument("--limit", type=int, default=0, help="batasi jumlah ujaran (0 = semua)")
    ap.add_argument("--run-name", default=None)
    a = ap.parse_args()

    manifest = Path(a.manifest)
    rows = [r for r in csv.reader(manifest.open(encoding="utf-8"), delimiter="\t") if len(r) >= 2]
    if a.limit:
        rows = rows[:a.limit]
    if not rows:
        print("manifest kosong", file=sys.stderr)
        return 1

    from faster_whisper import WhisperModel
    t0 = time.perf_counter()
    model = WhisperModel(a.model, device="cpu", compute_type=a.compute_type, cpu_threads=a.threads, download_root=a.model_dir)
    load_s = time.perf_counter() - t0

    pairs, per_utt, total_audio, total_proc = [], [], 0.0, 0.0
    for audio, ref in rows:
        path = manifest.parent / audio
        t = time.perf_counter()
        segs, info = model.transcribe(str(path), language=a.language or None, vad_filter=not a.no_vad, beam_size=a.beam_size)
        hyp = " ".join(s.text.strip() for s in segs).strip()    # generator: dekode terjadi di sini
        proc = time.perf_counter() - t
        total_audio += info.duration
        total_proc += proc
        pairs.append((ref, hyp))
        per_utt.append((audio, round(info.duration, 2), round(proc, 2), round(metrics.wer(ref, hyp), 4), ref, hyp))
        print(f"{audio}: WER={per_utt[-1][3]:.3f} RTF={proc / info.duration if info.duration else 0:.2f}")

    res = {"wer": metrics.corpus_rate(pairs, "word"), "cer": metrics.corpus_rate(pairs, "char"),
           "rtf": total_proc / total_audio if total_audio else 0.0,
           "audio_seconds_total": total_audio, "processing_seconds_total": total_proc,
           "model_load_seconds": load_s, "n_utterances": len(rows)}

    with start("asr-eval", a.run_name or f"{a.model}-{a.compute_type}-{a.tag}"):
        mlflow.log_params({"model_size": a.model, "compute_type": a.compute_type, "cpu_threads": a.threads,
                           "beam_size": a.beam_size, "language": a.language, "vad": not a.no_vad,
                           "dataset": a.tag, "cpu_limit": a.cpus})
        mlflow.log_metrics(res)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "per_utterance.tsv"
            with p.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f, delimiter="\t")
                w.writerow(["audio", "durasi_dtk", "proses_dtk", "wer", "referensi", "hipotesis"])
                w.writerows(per_utt)
            mlflow.log_artifact(str(p))
    print({k: round(v, 4) for k, v in res.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

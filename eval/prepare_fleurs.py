"""Unduh subset FLEURS bahasa Indonesia (CC BY 4.0) dan tulis manifest data/test/asr/fleurs.tsv.
Menarik berkas test.tsv dan audio/test.tar.gz dari repo dataset google/fleurs di Hugging Face.
CATATAN: belum diuji terhadap server Hugging Face; jika struktur repo berubah, sesuaikan konstanta di bawah."""
import argparse
import csv
import tarfile
from pathlib import Path

from huggingface_hub import hf_hub_download

REPO, LANG = "google/fleurs", "id_id"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--out", default="data/test/asr")
    a = ap.parse_args()
    out = Path(a.out)
    (out / "fleurs").mkdir(parents=True, exist_ok=True)

    tsv = hf_hub_download(REPO, f"data/{LANG}/test.tsv", repo_type="dataset")
    tar = hf_hub_download(REPO, f"data/{LANG}/audio/test.tar.gz", repo_type="dataset")

    rows = []
    for r in csv.reader(open(tsv, encoding="utf-8"), delimiter="\t"):
        # kolom FLEURS: id, nama_berkas, transkripsi_mentah, transkripsi_ternormalisasi, fonem, jumlah_sampel, gender
        if len(r) >= 4:
            rows.append((r[1], r[2]))
    rows = rows[:a.n]
    wanted = {name: text for name, text in rows}

    found = {}
    with tarfile.open(tar) as t:
        for m in t:
            base = Path(m.name).name
            if base in wanted and m.isfile():
                m.name = base
                t.extract(m, out / "fleurs")
                found[base] = wanted[base]
    with (out / "fleurs.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        for name, text in found.items():
            w.writerow([f"fleurs/{name}", text])
    print(f"{len(found)} ujaran ditulis ke {out / 'fleurs.tsv'}")
    return 0 if found else 1


if __name__ == "__main__":
    raise SystemExit(main())

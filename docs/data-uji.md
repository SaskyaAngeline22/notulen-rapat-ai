# Data uji dan evaluasi

Data uji **tidak** masuk repository publik (privasi rekaman rapat). Versi data dilacak dengan DVC (`scripts/dvc-setup.sh`), remote berupa direktori lokal.

## Struktur

```
data/test/
├── asr/
│   ├── fleurs.tsv            # dibuat oleh `make data-fleurs`
│   ├── fleurs/*.wav
│   ├── rapat.tsv             # rekaman rapat nyata (izin peserta, anonimisasi)
│   └── rapat/*.wav
└── summary/
    └── rapat-01.json ...
```

## Format manifest ASR (`*.tsv`, tanpa header)

```
rapat/rapat-01.wav<TAB>transkrip referensi buatan kelompok
```
Path audio relatif terhadap folder manifest. Transkrip referensi ditulis manual (tanda baca dan huruf besar diabaikan oleh WER).

## Format data ringkasan (`summary/*.json`)

```json
{
  "id": "rapat-01",
  "transcript": "teks transkrip (hasil Whisper yang sudah dikoreksi atau referensi)",
  "reference_summary": "ringkasan referensi 2-4 kalimat",
  "reference_action_items": [{"task": "Ani menyiapkan slide", "owner": "Ani", "due": "Jumat"}]
}
```

## Menjalankan

```bash
make data-fleurs                 # subset FLEURS Indonesia (butuh internet)
docker compose up -d mlflow ollama ollama-pull
make eval-asr-compare            # tiny, base, small -> MLflow http://localhost:5000
make eval-summary                # butuh ollama + model sudah ditarik
```

## Cara membaca metrik

- **WER/CER**: tingkat korpus (total kesalahan / total kata atau karakter referensi). Teks dinormalisasi: huruf kecil, tanda baca dibuang.
- **RTF**: waktu proses / durasi audio, tanpa waktu memuat model (dicatat terpisah sebagai `model_load_seconds`). Catat juga batas CPU saat uji lewat `--cpus`, karena RTF bergantung padanya.
- **ROUGE-1/2/L (F1)**: tokenisasi per kata (spasi), tanpa stemming. Angkanya tidak sebanding dengan ROUGE bahasa Inggris di paper.
- **Action items**: pencocokan satu-satu berdasarkan kemiripan kata pada teks tugas (Jaccard >= 0,4). Ini pendekatan kasar; periksa manual `predictions.jsonl` untuk kesalahan fakta (halusinasi), sesuai proposal.
- Target di proposal: WER <= 25% (rapat) dan <= 20% (Common Voice/FLEURS), RTF <= 1,0 pada 4 core, ROUGE-L >= 0,30, recall action items >= 60%. Kalibrasi ulang setelah baseline tercatat.

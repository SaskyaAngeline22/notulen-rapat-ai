#!/usr/bin/env python3
"""Cetak commit SHA (revision) terbaru model di Hugging Face untuk dikunci di docs/model-card.md.
Pakai: pip install huggingface_hub && python scripts/pin-model-revisions.py"""
from huggingface_hub import HfApi

for repo in ("Systran/faster-whisper-tiny", "Systran/faster-whisper-base", "Systran/faster-whisper-small",
             "Qwen/Qwen2.5-1.5B-Instruct"):
    info = HfApi().model_info(repo)
    print(f"{repo}\trevision={info.sha}\tlisensi={info.card_data.get('license') if info.card_data else '?'}")

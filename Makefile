# Alur yang dapat diulang. Jalankan `make help`.
SHELL := /bin/bash
EVAL_VENV ?= .venv-eval
PY := $(EVAL_VENV)/bin/python
MODEL ?= small
export MLFLOW_TRACKING_URI ?= http://localhost:5000
export OLLAMA_URL ?= http://localhost:11434

.PHONY: help up down build push deploy test eval eval-setup eval-asr eval-asr-compare eval-summary sizes data-fleurs

help:
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*##/ -/'

up: ## jalankan seluruh sistem lokal (compose)
	docker compose up --build -d

down: ## hentikan sistem lokal
	docker compose down

build: ## build semua image
	docker compose build

push: ## push image ke GHCR (butuh docker login ghcr.io dan GHCR_OWNER di .env)
	docker compose push

deploy: ## terapkan manifest Kubernetes (folder k8s/ milik peran 3) ke kind
	kubectl apply -k k8s/

test: eval-setup ## uji metrik evaluasi (tanpa model/Ollama)
	$(PY) tests/test_eval.py

eval-setup: ## buat virtualenv untuk skrip evaluasi
	@test -x $(PY) || (python3 -m venv $(EVAL_VENV) && $(EVAL_VENV)/bin/pip install -q -r eval/requirements.txt)

eval: eval-asr eval-summary ## evaluasi lengkap: ASR (MODEL=small) + peringkas, dicatat ke MLflow

eval-asr: eval-setup ## WER/CER/RTF untuk semua data/test/asr/*.tsv
	@ls data/test/asr/*.tsv >/dev/null 2>&1 || (echo "belum ada manifest di data/test/asr/ (lihat docs/data-uji.md)"; exit 1)
	@for f in data/test/asr/*.tsv; do \
	  $(PY) eval/eval_asr.py --manifest $$f --model $(MODEL) --model-dir models --tag $$(basename $$f .tsv) || exit 1; done

eval-asr-compare: eval-setup ## bandingkan tiny, base, small
	@for m in tiny base small; do $(MAKE) --no-print-directory eval-asr MODEL=$$m || exit 1; done

eval-summary: eval-setup ## ROUGE dan action items untuk data/test/summary/*.json (butuh Ollama jalan)
	$(PY) eval/eval_summary.py

data-fleurs: eval-setup ## unduh subset FLEURS Indonesia (butuh internet)
	$(PY) eval/prepare_fleurs.py --n 200

sizes: ## catat ukuran image ke docs/image-sizes.md
	./scripts/image-sizes.sh

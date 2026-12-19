# Alur yang dapat diulang. Jalankan `make help`.
SHELL := /bin/bash
EVAL_VENV ?= .venv-eval
PY := $(EVAL_VENV)/bin/python
MODEL ?= small
export MLFLOW_TRACKING_URI ?= http://localhost:5000
export OLLAMA_URL ?= http://localhost:11434

 -include .env
GHCR_OWNER ?= saskyaangeline22
TAG ?= latest
GHCR_OWNER := $(strip $(GHCR_OWNER))
TAG := $(strip $(TAG))
GRAFANA_ADMIN_PASSWORD := $(strip $(GRAFANA_ADMIN_PASSWORD))
IMAGES := backend-api asr-service summarizer-service frontend mlflow
S ?= b
USERS ?= 4
DURATION ?= 300
RUNS ?= 3
AUDIO ?= data/test/asr/rapat/rapat-01.wav

.PHONY: check-cgroup kind-up kind-down kind-load secret monitoring skenario analyze k8s-validate dvc-setup smoke-asr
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

deploy: ## terapkan konfigurasi akhir (k8s/overlays/final) ke kind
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

# ---------------- Kubernetes (kind) dan eksperimen ----------------
check-cgroup: ## pastikan Docker memakai cgroup v2 (wajib untuk eksperimen throttling/OOM)
	@docker info 2>/dev/null | grep -i "cgroup version" | grep -q 2 && echo "cgroup v2 OK" || (echo "cgroup BUKAN v2: lihat docs/eksperimen.md (WSL2/Docker Desktop)"; exit 1)

kind-up: check-cgroup ## buat cluster kind satu node + metrics-server
	kind create cluster --config k8s/kind-cluster.yaml
	kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
	kubectl -n kube-system patch deploy metrics-server --type=json -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'

kind-down: ## hapus cluster kind
	kind delete cluster --name rapatku

kind-load: build ## muat image lokal ke kind (cadangan bila GHCR privat atau internet tidak stabil)
	@for s in $(IMAGES); do kind load docker-image ghcr.io/$(GHCR_OWNER)/dockerlab-$$s:$(TAG) --name rapatku || exit 1; done

secret: ## buat Secret kredensial Grafana dari .env (tidak masuk Git)
	@test -n "$(GRAFANA_ADMIN_PASSWORD)" || (echo "isi GRAFANA_ADMIN_PASSWORD di .env"; exit 1)
	kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f -
	kubectl -n monitoring create secret generic grafana-admin --from-literal=admin-user=admin --from-literal=admin-password="$(GRAFANA_ADMIN_PASSWORD)" --dry-run=client -o yaml | kubectl apply -f -

monitoring: secret ## pasang Prometheus + Grafana (kube-prometheus-stack), dashboard, dan ServiceMonitor
	helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
	helm upgrade --install kps prometheus-community/kube-prometheus-stack -n monitoring -f k8s/monitoring-values.yaml
	kubectl -n monitoring create configmap rapatku-dashboard --from-file=rapatku-asr.json=k8s/dashboard-rapatku.json --dry-run=client -o yaml | kubectl apply -f -
	kubectl -n monitoring label configmap rapatku-dashboard grafana_dashboard=1 --overwrite
	kubectl apply -f k8s/monitoring/servicemonitors.yaml

skenario: ## jalankan satu skenario: make skenario S=b USERS=4 DURATION=300 RUNS=3 AUDIO=...
	./scripts/run_skenario.sh $(S) $(USERS) $(DURATION) $(AUDIO) $(RUNS)

analyze: ## ringkas data mentah di hasil/ menjadi tabel dan grafik (docs/hasil-eksperimen/)
	python3 scripts/analyze_results.py

k8s-validate: ## build semua overlay dengan kustomize lalu validasi dengan kubeconform
	@for o in k8s/overlays/*/; do echo "== $$o"; kustomize build $$o | kubeconform -strict -summary || exit 1; done

dvc-setup: ## inisialisasi DVC untuk data/test (remote lokal): DVC_REMOTE=/path make dvc-setup
	./scripts/dvc-setup.sh

smoke-asr: ## bukti bobot Whisper ada di image: jalan tanpa jaringan dan model termuat
	./scripts/smoke-asr-image.sh

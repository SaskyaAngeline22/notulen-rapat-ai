# RapatKu AI: Kubernetes dan Resource Management

Bagian Anggota 3 (Raihana Ayla Azzahra, 25032014077): cluster Kubernetes, eksperimen requests/limits, HPA, uji OOM, self-healing, serta monitoring Prometheus dan Grafana.

Aplikasi RapatKu AI (frontend, backend-api, asr-service, summarizer) dibuat Anggota 1 dan 2. Semua angka di repo ini berasal dari **service tiruan (placeholder)** dengan beban CPU dan memori buatan, bukan Whisper asli. Pengukuran final dilakukan setelah image asli dipasang.

## Isi repo

| Folder | Isi |
|---|---|
| `k8s/kind-cluster.yaml` | Cluster kind (1 control-plane, 1 worker), port 8080 dan 3000 |
| `k8s/base/` | Manifest Kustomize: namespace, PVC, Redis, frontend, asr-service tiruan |
| `k8s/asr-hpa.yaml` | HPA asr-service (CPU 70%, 1 sampai 2 replika) |
| `k8s/monitoring-values.yaml` | Pengaturan Prometheus dan Grafana (Helm) |
| `k8s/dashboard-rapatku.json` | Dashboard Grafana: throttling, CPU, memori, restart |
| `scripts/` | Skrip eksperimen dan penyalaan cluster |
| `hasil/` | Data mentah dan ringkasan hasil uji |

## Menjalankan

```bash
# 1. Buat cluster
kind create cluster --config k8s/kind-cluster.yaml

# 2. Siapkan rahasia (isi nilainya sendiri), lalu pasang manifest
cp k8s/base/secret.env.example k8s/base/secret.env
kubectl apply -k k8s/base

# 3. Monitoring
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install kps prometheus-community/kube-prometheus-stack -n monitoring --create-namespace -f k8s/monitoring-values.yaml
kubectl -n monitoring create configmap rapatku-dashboard --from-file=rapatku-asr.json=k8s/dashboard-rapatku.json
kubectl -n monitoring label configmap rapatku-dashboard grafana_dashboard=1
```

metrics-server perlu dipasang dengan opsi `--kubelet-insecure-tls` agar HPA dan `kubectl top` bekerja di kind. Setelah laptop atau WSL dimatikan, nyalakan lagi dengan `scripts/start_cluster.sh`. Grafana: `http://localhost:3000`.

## Hasil sementara (beban tiruan)

| Eksperimen | Temuan |
|---|---|
| CPU limit 1, 2, 4 core (A, B, C) | Limit 1 core 2,3 sampai 2,7 kali lebih lambat daripada limit 2 core; pembanding proporsional 2 kali |
| Throttling limit 1 core | 1835 dari 1841 periode terkena throttle (99,7%) |
| Uji OOM (D) | OOMKilled (exit code 137) di limit 600Mi; aman di 640Mi ke atas |
| HPA (E) | Median turun sekitar 14 sampai 30%; replika kedua melayani sekitar 79 detik setelah beban |
| Self-healing | Pod pengganti siap dalam 17 detik (1 percobaan) |

Batasan: sebagian besar uji hanya 1 putaran, kebisingan antarputaran sekitar 13 sampai 20%, dan hasil final menunggu image asli.

## Tidak ada di repo

`k8s/base/secret.env` (kredensial), bobot model, image Docker, dan rekaman rapat.

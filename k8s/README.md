# RapatKu AI: Kubernetes dan Resource Management

Semua service proposal ada di sini sebagai manifest Kustomize dan berjalan dengan **image asli** (bukan tiruan).

| Path | Isi |
|---|---|
| `kind-cluster.yaml` | Cluster kind **satu node** (port host 8080 = frontend, 3000 = Grafana) |
| `base/` | Namespace, ConfigMap, 3 PVC, Deployment+Service: redis, backend-api, asr-service, summarizer-service (+sidecar Ollama, init container penarik model), frontend (+exporter Nginx), mlflow |
| `hpa/asr-hpa.yaml` | HPA asr-service: CPU 70% dari request, 1-2 replika, scale-down lambat (300 dtk) |
| `overlays/skenario-a..e/` | Variasi `resources` asr-service untuk eksperimen (lihat `docs/eksperimen.md`) |
| `overlays/final/` | Konfigurasi demo (B + HPA). Ubah setelah profiling |
| `monitoring-values.yaml`, `monitoring/servicemonitors.yaml` | kube-prometheus-stack dan target scrape `/metrics` |
| `dashboard-rapatku.json` | Dashboard Grafana: throttling, CPU, memori, restart, request, latency, error, antrean, RTF, replika, OOM |

## Menjalankan

```bash
cp .env.example .env              # isi GHCR_OWNER (saskyaangeline22) dan GRAFANA_ADMIN_PASSWORD
make check-cgroup                 # harus cgroup v2
make kind-up                      # cluster + metrics-server
make kind-load                    # muat image lokal ke kind (atau push ke GHCR lalu biarkan kind menarik)
make deploy                       # kubectl apply -k k8s/
make monitoring                   # Prometheus + Grafana + dashboard + ServiceMonitor
kubectl -n rapatku get pods -w    # pod summarizer lama saat pertama kali (menarik model Qwen ~1 GB)
```

Buka `http://localhost:8080` (aplikasi) dan `http://localhost:3000` (Grafana, user `admin`).

## Catatan penting

- **Kapasitas node**: satu replika asr-service meminta 2 CPU; total request seluruh sistem sekitar 2,9 CPU. Replika kedua (HPA / skenario E) butuh node dengan minimal 5 sampai 6 core. Di 4 core replika kedua akan `Pending`; turunkan request asr atau jalankan E dengan request 1 CPU dan catat itu di laporan.
- Secret: kredensial Grafana dibuat `make secret` dari `.env` (tidak masuk Git). MLflow hanya ClusterIP dan tidak diekspos keluar cluster, jadi tidak memakai kredensial.
- Validasi manifest tanpa cluster: `make k8s-validate` (juga dijalankan CI).
- Data lama dengan beban tiruan ada di `hasil/pilot-placeholder/`.

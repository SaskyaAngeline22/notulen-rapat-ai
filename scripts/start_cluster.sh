#!/usr/bin/env bash
# Menyalakan kembali lingkungan RapatKu setelah terminal atau laptop ditutup.
if ! docker info >/dev/null 2>&1; then
  echo "Menyalakan Docker (butuh password sudo)..."
  sudo service docker start
  sleep 5
fi
docker start rapatku-control-plane rapatku-worker >/dev/null 2>&1
echo "Menunggu API Kubernetes (maksimal 3 menit)..."
for i in $(seq 1 36); do
  kubectl get nodes >/dev/null 2>&1 && break
  sleep 5
done
kubectl wait --for=condition=Ready node --all --timeout=180s
echo "Menunggu pod aplikasi dan monitoring (maksimal 5 menit)..."
kubectl -n rapatku wait --for=condition=Ready pod --all --timeout=300s
kubectl -n monitoring wait --for=condition=Ready pod --all --timeout=300s
echo "=== Pod yang belum siap (kosong berarti semua siap) ==="
kubectl get pods -A --no-headers | grep -vE "Running|Completed"
echo "=== Cek alamat ==="
curl -s -o /dev/null -m 5 -w "Frontend  localhost:8080 -> HTTP %{http_code}\n" http://localhost:8080/
curl -s -o /dev/null -m 5 -w "Grafana   localhost:3000 -> HTTP %{http_code}\n" http://localhost:3000/login

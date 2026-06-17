#!/usr/bin/env bash
# XB overhead: baseline OFF vs sync ON vs outbox ON @ 100k/200k/300k.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BENCH="$ROOT/benchmark"
cd "$BENCH"
if docker ps --format '{{.Names}}' | grep -qx audit-bench-odoo; then
  echo "Using existing audit-bench stack on :8069"
else
  docker compose up -d
fi
for i in $(seq 1 30); do
  if curl -sf -o /dev/null "http://127.0.0.1:8069/web/login" 2>/dev/null; then
    break
  fi
  sleep 2
done
echo "Upgrading xb_audit_trail on audit_xb (outbox table)…"
docker compose exec -T odoo odoo \
  -c /etc/odoo/odoo.conf \
  -d audit_xb \
  -u xb_audit_trail \
  --stop-after-init 2>&1 | tail -8
docker compose restart odoo
sleep 8
exec python3 scripts/run_benchmark_overhead.py "$@"

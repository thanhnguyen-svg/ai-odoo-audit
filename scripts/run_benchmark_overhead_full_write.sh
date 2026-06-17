#!/usr/bin/env bash
# FULL write overhead: create + write phone @ 100k/200k/300k.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BENCH="$ROOT/benchmark"
cd "$BENCH"
if ! docker ps --format '{{.Names}}' | grep -qx audit-bench-odoo; then
  docker compose up -d
  sleep 10
fi
for i in $(seq 1 30); do
  curl -sf -o /dev/null "http://127.0.0.1:8069/web/login" 2>/dev/null && break
  sleep 2
done
exec python3 scripts/run_benchmark_overhead_full_write.py "$@"

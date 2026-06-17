#!/usr/bin/env bash
# sale.order @ 100k: create + write + confirm, baseline vs audit FAST.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec python3 "$ROOT/benchmark/scripts/run_benchmark_sale_order_scale.py" \
  --url "http://127.0.0.1:8069" \
  --db ai_audit_lab \
  --pg-container ai-audit-pg \
  --scale 100000 \
  "$@"

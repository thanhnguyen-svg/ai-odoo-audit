#!/usr/bin/env bash
# Wrapper: chạy benchmark lab (5 module) từ root dự án.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BENCH="$ROOT/benchmark"
cd "$BENCH"
docker compose up -d
if [[ "${1:-}" == "--init" ]]; then
  bash scripts/init_databases.sh
  shift
fi
exec python3 scripts/run_benchmark_scale.py "$@"

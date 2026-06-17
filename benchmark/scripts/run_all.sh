#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$DIR")"
cd "$ROOT"

chmod +x scripts/*.sh 2>/dev/null || true

echo "=== 1/4 Init Docker + databases ==="
bash scripts/init_databases.sh

echo "=== 2/4 Static analysis ==="
python3 scripts/analyze_modules.py

echo "=== 3/4 Benchmark (may take several minutes) ==="
python3 scripts/run_benchmark.py

echo "=== 4/4 HTML report ==="
python3 scripts/build_report.py

echo "Done: $ROOT/report/audit-comparison-report.html"

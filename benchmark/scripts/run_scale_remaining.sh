#!/usr/bin/env bash
# Run scale benchmark for modules not yet in benchmark_scale_results.json, then refresh HTML.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
LOG="$ROOT/results/scale_full_run.log"

run_one() {
  local key=$1
  echo "======== $(date -Iseconds) START $key ========" | tee -a "$LOG"
  python3 scripts/run_benchmark_scale.py --only "$key" 2>&1 | tee -a "$LOG"
  python3 scripts/update_conclusion_html.py
  echo "======== $(date -Iseconds) DONE $key ========" | tee -a "$LOG"
}

for key in inom top zehn; do
  run_one "$key"
done

python3 scripts/update_conclusion_html.py
echo "All scale benchmarks finished." | tee -a "$LOG"

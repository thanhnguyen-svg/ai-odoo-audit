#!/usr/bin/env bash
# Chạy scale benchmark cho xb_audit_trail (lab :8069).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec "$ROOT/scripts/run_benchmark.sh" --only xb --scales 1000,100000,300000,500000 "$@"

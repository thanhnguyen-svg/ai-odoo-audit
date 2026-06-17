#!/usr/bin/env bash
# Export report HTML files to PDF (google-chrome headless).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPORT="$ROOT/report"
CHROME="${CHROME:-google-chrome}"

export_one() {
  local name=$1
  local html="$REPORT/${name}.html"
  local pdf="$REPORT/${name}.pdf"
  if [[ ! -f "$html" ]]; then
    echo "skip: $html not found" >&2
    return 1
  fi
  "$CHROME" --headless --disable-gpu --no-sandbox \
    --print-to-pdf="$pdf" "file://${html}" 2>/dev/null
  echo "Wrote $pdf"
}

export_one "audit-comparison-report"
export_one "xb_unified_audit-blueprint"
export_one "xb_unified_audit-blueprint-v1.0.1"

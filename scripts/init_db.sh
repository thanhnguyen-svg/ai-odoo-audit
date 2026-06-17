#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DB="${DB:-ai_audit_lab}"
MODULES="${MODULES:-base,web,bus,mail,base_setup,attachment_indexation,xb_web_utils,xb_mcp,xb_ai,xb_audit_trail,xb_audit_ai}"

echo "Creating DB ${DB} and installing: ${MODULES}"
docker exec ai-audit-odoo odoo \
  -c /etc/odoo/odoo.conf \
  -d "${DB}" \
  -i "${MODULES}" \
  --stop-after-init \
  --without-demo=all

echo "Done. Open http://127.0.0.1:8069/web/login?db=${DB} (admin/admin)"

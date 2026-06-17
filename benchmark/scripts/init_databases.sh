#!/usr/bin/env bash
# Create 5 databases and install one audit module per DB (Odoo 17).
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
COMPOSE_DIR="$(dirname "$DIR")"
cd "$COMPOSE_DIR"

echo "=== Docker up ==="
docker compose up -d
echo "Waiting for Odoo..."
for i in $(seq 1 60); do
  if curl -sf -o /dev/null "http://127.0.0.1:8069/web/login" 2>/dev/null; then
    break
  fi
  sleep 3
done

install_db() {
  local db="$1"
  local modules="$2"
  echo "=== DB $db modules: $modules ==="
  docker compose exec -T odoo odoo \
    -c /etc/odoo/odoo.conf \
    -d "$db" \
    -i "$modules" \
    --without-demo=all \
    --stop-after-init 2>&1 | tail -25
}

# base + web for all; mail for zehntech
install_db audit_oca "base,web,auditlog"
install_db audit_inom "base,web,bus,inom_audit_trail"
install_db audit_top "base,web,top_user_audit_log"
install_db audit_zehn "base,web,mail,zehntech_auditlogs"
install_db audit_xb "base,web,bus,xb_audit_trail"

echo "=== Restart Odoo HTTP ==="
docker compose restart odoo
sleep 8
curl -sf -o /dev/null "http://127.0.0.1:8069/web/login" && echo "Odoo ready on :8069"

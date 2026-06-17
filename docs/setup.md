# Setup — Dev Lab

## Prerequisites

- Docker + Docker Compose
- Sibling repo: [`cc1/ai_core`](../../ai_core) (for `xb_ai`, `xb_mcp`, `xb_web_utils`)

## Start stack

```bash
cd /home/xboss-dev/Source/cc1/ai-odoo-audit
docker compose up -d
```

| Service | Container | Port |
|---------|-----------|------|
| PostgreSQL 16 | `ai-audit-pg` | `5449` → 5432 |
| Odoo 17 | `ai-audit-odoo` | `8069` |

## Initialize database

Creates `ai_audit_lab` and installs audit + AI modules:

```bash
bash scripts/init_db.sh
```

Default modules (override with `MODULES` env):

```
base,web,bus,mail,base_setup,attachment_indexation,
xb_web_utils,xb_mcp,xb_ai,xb_audit_trail,xb_audit_ai
```

Open: http://127.0.0.1:8069/web/login?db=ai_audit_lab  
Login: `admin` / `admin`

## Configuration

Main config: [`config/odoo.conf`](../config/odoo.conf)

```ini
addons_path = /mnt/addons,/mnt/ai_core
workers = 0
```

- `./addons` mounted read-only at `/mnt/addons`
- `../ai_core` mounted read-only at `/mnt/ai_core`

## Custom database name

```bash
DB=my_audit_db bash scripts/init_db.sh
```

## Health endpoint

After DB is selected in the request context:

```bash
curl -s 'http://127.0.0.1:8069/xb_audit/health?db=ai_audit_lab' | jq
```

## Stop / reset

```bash
docker compose down          # keep volumes
docker compose down -v       # wipe DB + filestore
```

## Production notes

This compose file is for **local lab only** (`workers=0`, default admin password).  
For production: change credentials, enable workers, configure reverse proxy and backups.

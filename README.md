# AI Odoo Audit (CC1)

Unified audit trail for **Odoo 17** with AI analysis via [`cc1/ai_core`](../ai_core) (`xb_ai`, `xb_mcp`).

Former repo path: `cc1/ai-audit-system` → **`cc1/ai-odoo-audit`**.

## Modules

| Module | Description |
|--------|-------------|
| [`xb_audit_trail`](docs/modules.md#xb_audit_trail) | FAST audit engine, rules, logs, retention, admin dashboard, optional outbox |
| [`xb_audit_ai`](docs/modules.md#xb_audit_ai) | MCP tools, Audit Analyst agent, intelligence dashboard |

## Quick start

```bash
cd /home/xboss-dev/Source/cc1/ai-odoo-audit
docker compose up -d
bash scripts/init_db.sh
```

- **Odoo:** http://127.0.0.1:8069 — login `admin` / `admin`
- **Database:** `ai_audit_lab`
- **Postgres:** localhost `5449`

## Addons path

Docker mounts:

- `./addons` — this project
- `../ai_core` — XB AI stack (`xb_web_utils`, `xb_mcp`, `xb_ai`)

## Documentation

| Doc | Content |
|-----|---------|
| [docs/README.md](docs/README.md) | Documentation index |
| [docs/setup.md](docs/setup.md) | Docker lab, init DB, configuration |
| [docs/architecture.md](docs/architecture.md) | System design and write tiers |
| [docs/modules.md](docs/modules.md) | Module models, hooks, UI |
| [docs/ai-integration.md](docs/ai-integration.md) | MCP tools and Audit Analyst agent |
| [docs/rbac.md](docs/rbac.md) | Security groups and ACL behavior |
| [docs/outbox-tier.md](docs/outbox-tier.md) | Tier 1 transactional outbox (feature flag) |
| [docs/roadmap.md](docs/roadmap.md) | Phases, done items, deferred work |
| [benchmark/README.md](benchmark/README.md) | Benchmark lab vs OCA / Inom / Top / Zehn |

Legacy HTML blueprint: [docs/blueprint.html](docs/blueprint.html)

## Health check

```http
GET http://127.0.0.1:8069/xb_audit/health
```

Returns JSON: `status`, `active_rules`, optional `use_outbox` / `outbox` stats.

## Menus

- **Audit Trail** — rules, logs, dashboard, record timeline
- **Audit Intelligence** — volume stats (today, top users/models)
- **Audit AI Chat** — opens `xb_ai` with Audit Analyst agent

## Benchmark (optional)

```bash
bash scripts/run_benchmark.sh --init --scales 1000,100000,300000,500000
bash scripts/run_benchmark_xb.sh
```

See [benchmark/README.md](benchmark/README.md).

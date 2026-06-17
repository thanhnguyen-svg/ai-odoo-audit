# AI Odoo Audit — Documentation

Project: **AI Odoo Audit** (`cc1/ai-odoo-audit`)  
Stack: Odoo 17 · PostgreSQL 16 · `xb_audit_trail` + `xb_audit_ai` + `ai_core`

## Overview

This project provides a unified audit trail for Odoo with:

- **Rule-based logging** on CRUD (+ optional read / UI events)
- **FAST** mode (header-only on create) and **FULL** mode (field-level lines on write)
- **Admin dashboard** and per-record timeline in the UI
- **AI layer** via MCP tools and a read-only **Audit Analyst** agent

## Document map

| File | Description |
|------|-------------|
| [setup.md](setup.md) | Local dev lab: Docker, DB init, env vars |
| [architecture.md](architecture.md) | Components, data flow, write tiers (0–3) |
| [modules.md](modules.md) | `xb_audit_trail` and `xb_audit_ai` internals |
| [ai-integration.md](ai-integration.md) | MCP tools, agent prompts, menus |
| [rbac.md](rbac.md) | Audit User / Audit Manager groups |
| [outbox-tier.md](outbox-tier.md) | Async outbox writer (Tier 1, off by default) |
| [roadmap.md](roadmap.md) | Delivery phases and backlog |

## Related assets

| Path | Purpose |
|------|---------|
| [../benchmark/README.md](../benchmark/README.md) | Performance comparison lab |
| [../benchmark/report/](../benchmark/report/) | HTML benchmark reports |
| [blueprint.html](blueprint.html) | Original Vietnamese blueprint (HTML) |

## Repository layout

```
ai-odoo-audit/
├── addons/
│   ├── xb_audit_trail/    # Core audit engine
│   └── xb_audit_ai/       # AI / MCP integration
├── benchmark/             # Compare vs OCA, Inom, Top, Zehn
├── config/odoo.conf
├── docker-compose.yml
├── docs/                  # This folder
└── scripts/               # init_db, benchmark helpers
```

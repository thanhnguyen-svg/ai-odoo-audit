# Modules

## xb_audit_trail

**Version:** 17.0.1.2.1  
**Depends:** `base`, `web`, `bus`  
**Application:** Yes

### Models

| Model | Purpose |
|-------|---------|
| `xb.audit.rule` | One rule per model — methods, FAST/FULL, field filter, UI flags, group restriction |
| `xb.audit.log` | Audit event header (user, model, res_id, method, HTTP session) |
| `xb.audit.log.line` | Field-level old/new values (FULL write mode) |
| `xb.audit.retention` | Retention policy + purge cron |
| `xb.audit.http.session` | HTTP session correlation (OCA-style pattern) |
| `xb.audit.http.request` | Per-request metadata |
| `xb.audit.outbox` | Tier 1 queue with idempotency key |

### Rule modes

| Mode | create | write |
|------|--------|-------|
| **fast** | Log header only | Field lines for tracked fields |
| **full** | Full detail | Full field lines |

### Rule flags (per method)

- `log_create`, `log_read`, `log_write`, `log_unlink`
- UI: `track_view`, `track_print`, `track_export`, `track_import`, `track_archive`
- Optional `field_ids` — restrict which fields appear in write logs
- Optional `group_id` — rule applies only to users in group

Rules are cached via `@tools.ormcache` on model name; cache clears on rule CRUD.

### Key APIs (Python)

| Method | Model | Description |
|--------|-------|-------------|
| `get_timeline(model, res_id, ...)` | `xb.audit.rule` | Structured timeline for one record |
| `get_dashboard_data()` | `xb.audit.rule` | Today stats: counts, top users/models |
| `search_audit_logs(...)` | `xb.audit.log` | Filtered log search with ACL |
| `log_ui_event(model, res_id, method)` | `xb.audit.rule` | Record UI trace event |

### Frontend (OWL)

| Asset | Location | Purpose |
|-------|----------|---------|
| Audit dashboard | `static/src/dashboard/` | Admin volume charts |
| Record timeline | `static/src/record/` | Timeline panel on form views |

### HTTP routes

| Route | Auth | Purpose |
|-------|------|---------|
| `GET /xb_audit/health` | none | Health + rule/outbox stats |
| `POST /xb_audit/log_ui_event` | user | UI trace events |

### Tests

- `tests/test_audit_hook.py` — base hook behavior
- `tests/test_audit_outbox.py` — outbox relay

---

## xb_audit_ai

**Version:** 17.0.1.0.0  
**Depends:** `xb_audit_trail`, `xb_mcp`, `xb_ai`  
**Application:** No

### Integration points

- Extends `xb_mcp.mixin` with `@mcp_tool` audit tools
- Defines **Audit Analyst** agent in `data/agent.xml`
- Intelligence dashboard OWL: `static/src/intelligence/`

### Menus (via `views/menus.xml`)

- Audit Intelligence dashboard
- Audit AI Chat → `action_start_chat` with Audit Analyst

See [ai-integration.md](ai-integration.md) for MCP tool schemas.

### Tests

- `tests/test_mcp_audit.py` — MCP tool contracts

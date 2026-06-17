# Architecture

## High-level flow

```
User → Odoo UI (Dashboard / Chat / Record timeline)
         ↓
    xb_ai.session + Audit Analyst agent
         ↓
    xb_mcp tools (audit_*)
         ↓
    xb_audit_trail (rules → logs → retention)
         ↓
    PostgreSQL
```

## Core components

| Layer | Module | Responsibility |
|-------|--------|----------------|
| Hook | `xb_audit_trail` | Extends `base` — intercepts create/write/unlink/read |
| Rules | `xb_audit_trail` | Per-model config: methods, FAST/FULL, UI trace flags |
| Logs | `xb_audit_trail` | `xb.audit.log` + `xb.audit.log.line` |
| HTTP | `xb_audit_trail` | Session/request correlation, UI event JSON route |
| Outbox | `xb_audit_trail` | Optional async relay (Tier 1, feature flag) |
| AI | `xb_audit_ai` | MCP tools + Audit Analyst agent + intelligence UI |

## Audit hook (`base` inherit)

File: `addons/xb_audit_trail/models/base_audit.py`

- Skips audit models, transient/abstract models, and context `xb_audit_skip`
- **create** → `_audit_log_simple`
- **write** → snapshot before write → `_audit_log_write` after
- **unlink** → `_audit_log_simple`
- **read** → only if rule enables `log_read`

## Write tiers (roadmap)

### Tier 0 — Sync direct (default, production)

```
Odoo CRUD → rule engine → xb.audit.log (same transaction)
```

- Lowest latency for FAST create
- Benchmark: ≥1 270 records/s @ FAST create (lab conditions)

### Tier 1 — Transactional outbox (scaffold, OFF)

```
Odoo CRUD → rule engine → xb.audit.outbox (same TX)
              ↓ cron relay (~1 min)
         xb.audit.log
```

See [outbox-tier.md](outbox-tier.md).

### Tier 2 — WAL / Debezium (deferred)

Shadow audit for SQL outside ORM (migrations, bulk import). Does not replace semantic timeline (user, rule, UI trace).

### Tier 3 — Kafka pipeline (deferred)

For high volume (≥500k events/day) or fan-out to SIEM / Elasticsearch / S3.

## Tier migration gates

| Trigger | Action |
|---------|--------|
| p95 on `sale.order` / `account.move` fails KPI | Enable Tier 1 outbox |
| Need capture outside ORM | Plan Tier 2 |
| Enterprise volume / multi-sink | Plan Tier 3 |

## UI trace (opt-in per rule)

Frontend posts to:

```http
POST /xb_audit/log_ui_event  (JSON-RPC, auth=user)
```

Methods: `view`, `print`, `export`, `import`, `archive` — controlled by rule flags (`track_view`, etc.).

## Retention

- Default policy: 90 days (cron purge)
- Model: `xb.audit.retention`

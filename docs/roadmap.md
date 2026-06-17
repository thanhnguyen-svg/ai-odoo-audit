# Roadmap

## Delivered (MVP)

### P0 — Core audit ✅

- Hook `base` create / write / unlink / read
- Rule model FAST / FULL + ORM cache
- Log + log lines + demo rule on `res.partner`
- Retention cron (90-day purge)

### P1 — Admin UX ✅

- Views: rules, logs, menus
- OWL dashboard (`get_dashboard_data()`)
- RBAC: Audit User / Audit Manager

### P2 — UI trace ✅

- Rule flags: track_view, print, export, import, archive
- JSON route `/xb_audit/log_ui_event`

### P3 — AI layer ✅

- MCP: timeline, search, find record, dashboard stats
- Agent Audit Analyst + suggestion prompts
- Intelligence dashboard + Audit AI Chat menu
- `get_timeline()` + ACL filter on search

### P4 — Hardening ✅ (MVP scope)

- Unit tests: hook + MCP
- Benchmark lab DB `audit_xb` + scripts
- DB indexes `(model_name, res_id, create_date)`
- HTTP session/request correlation
- Record form audit timeline (OWL)
- Health endpoint `GET /xb_audit/health`

### P5 — Tier 1 outbox ✅ (scaffold)

- Model `xb.audit.outbox` + idempotency key
- Relay cron + dispatch from rule engine
- Feature flag `xb_audit_trail.use_outbox` (default OFF)

---

## Next / in progress

| ID | Task | Priority |
|----|------|----------|
| P5-4 | Staging KPI gate before enabling outbox in production | High |
| — | PG monthly partition for `xb.audit.log` | Defer v2 |

---

## Deferred

| Item | Phase | Notes |
|------|-------|-------|
| Tier 2 — Debezium / WAL shadow audit | 3–4 | Capture ORM bypass; does not replace semantic timeline |
| Tier 3 — Kafka → ES / S3 / SIEM | 5+ | ≥500k events/day or enterprise fan-out |
| Meta-audit — log AI Q&A sessions | TBD | Privacy + retention policy needed |
| S3 cold storage / Elasticsearch | v2 | With Tier 3 |

---

## Benchmark lab

Compare `xb_audit_trail` against:

| Key | Module |
|-----|--------|
| `oca` | OCA `auditlog` |
| `inom` | `inom_audit_trail` |
| `top` | `top_user_audit_log` |
| `zehn` | `zehntech_auditlogs` |
| `xb` | `xb_audit_trail` (this project) |

Reports: `benchmark/report/audit-comparison-report.html`

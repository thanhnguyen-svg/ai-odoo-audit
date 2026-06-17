# AI Integration

## Stack dependency

```
xb_audit_ai → xb_audit_trail
            → xb_mcp (MCP tool registry)
            → xb_ai (agents, chat sessions)
```

Requires [`cc1/ai_core`](../../ai_core) on `addons_path`.

## Audit Analyst agent

Defined in `addons/xb_audit_ai/data/agent.xml`:

| Property | Value |
|----------|-------|
| Name | Audit Analyst |
| Read-only | Yes |
| Role | Answer who changed what, when, on which records |

### Essential tools

- `audit_get_timeline`
- `audit_search_logs`
- `audit_find_record`
- `audit_dashboard_stats`
- `ask_user`, `list_models`, `search_read`, `search_count`

### Suggested prompts (UI)

1. **Record timeline** — show history for a given model + record
2. **By user today** — summarize today's audit activity

### Agent behavior (summary)

1. Resolve record first (`audit_find_record` or tight `search_read`)
2. Fetch history (`audit_get_timeline` or `audit_search_logs`)
3. Summarize chronologically with facts from tool output only
4. Respect user language; never invent data hidden by ACL

## MCP tools

Implementation: `addons/xb_audit_ai/models/mcp_audit_tools.py`

### audit_get_timeline

Return structured audit timeline for one record.

| Parameter | Type | Required |
|-----------|------|----------|
| `model_name` | string | yes |
| `res_id` | integer | yes |
| `limit` | integer | default 100 |
| `date_from` | string (ISO UTC) | no |
| `date_to` | string (ISO UTC) | no |

### audit_search_logs

Search logs by user, model, record, method, date range.

| Parameter | Type | Notes |
|-----------|------|-------|
| `user_id` | integer | optional |
| `model_name` | string | optional |
| `res_id` | integer | optional |
| `method` | enum | create, read, write, unlink, view, print, export, import, archive |
| `date_from` / `date_to` | string | optional |
| `limit` | integer | default 50 |

**ACL:** Regular users see logs only for records they can read; Audit Managers see all.

### audit_find_record

Find records by display name (`ilike`) before fetching timeline.

| Parameter | Type | Required |
|-----------|------|----------|
| `model_name` | string | yes |
| `search_term` | string | yes |
| `limit` | integer | default 10, max 25 |

### audit_dashboard_stats

Summary volume for today: counts, top users, top models. No parameters.

## Intelligence dashboard

OWL component under **Audit Trail → Intelligence Dashboard**:

- Reuses `get_dashboard_data()` from audit trail
- Link to Audit AI Chat

## Meta-audit (deferred)

Logging AI Q&A sessions themselves is **not** implemented in MVP. Planned for a future phase.

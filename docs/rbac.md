# RBAC & Access Control

## Security groups

Defined in `addons/xb_audit_trail/security/xb_audit_security.xml`:

| Group | XML ID | Capabilities |
|-------|--------|--------------|
| **Audit User** | `group_xb_audit_user` | Read audit logs scoped to record ACL |
| **Audit Manager** | `group_xb_audit_manager` | Configure rules; full log search; implies Audit User |

Default: `base.user_admin` and `base.user_root` are Audit Managers.

## Menu access

| Menu | Typical group |
|------|---------------|
| Audit Logs, Dashboard, Intelligence, AI Chat | Audit User |
| Configuration → Logging Rules | Audit Manager |

## Record-level ACL (AI + logs)

### Timeline & search

- **Audit User:** `get_timeline` and `search_audit_logs` filter to records the user can **read**
- **Audit Manager:** broader search via MCP (no record ACL filter on log search)

### MCP tools

All audit MCP tools are category `read` — they never mutate data.  
The Audit Analyst agent is marked `read_only=True`.

## Assigning groups (lab)

Settings → Users & Companies → Users → select user → **Audit Manager** or **Audit User**.

## Audit model protection

Audit internal models (`xb.audit.rule`, `xb.audit.log`, etc.) are excluded from the base audit hook to prevent recursive logging.

Access CSV: `addons/xb_audit_trail/security/ir.model.access.csv`

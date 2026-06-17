# -*- coding: utf-8 -*-
import json

from odoo import _, api, fields, models


class XbAuditLog(models.Model):
    _name = "xb.audit.log"
    _description = "XB Audit Log"
    _order = "create_date desc, id desc"
    _rec_name = "res_name"

    rule_id = fields.Many2one("xb.audit.rule", ondelete="set null", index=True)
    user_id = fields.Many2one("res.users", index=True, default=lambda self: self.env.uid)
    model_id = fields.Many2one("ir.model", index=True, ondelete="cascade")
    model_name = fields.Char(index=True)
    res_id = fields.Integer(index=True)
    res_name = fields.Char()
    method = fields.Selection(
        [
            ("create", "Create"),
            ("read", "Read"),
            ("write", "Update"),
            ("unlink", "Delete"),
            ("view", "View"),
            ("print", "Print"),
            ("export", "Export"),
            ("import", "Import"),
            ("archive", "Archive"),
        ],
        index=True,
    )
    ip_address = fields.Char()
    user_agent = fields.Char()
    browser = fields.Char()
    http_session_id = fields.Many2one("xb.audit.http.session", index=True, ondelete="set null")
    http_request_id = fields.Many2one("xb.audit.http.request", index=True, ondelete="set null")
    line_ids = fields.One2many("xb.audit.log.line", "log_id")

    def init(self):
        super().init()
        self.env.cr.execute("""
            CREATE INDEX IF NOT EXISTS xb_audit_log_model_res_date_idx
            ON xb_audit_log (model_name, res_id, create_date DESC)
        """)
        self.env.cr.execute("""
            CREATE INDEX IF NOT EXISTS xb_audit_log_create_date_idx
            ON xb_audit_log (create_date DESC)
        """)

    @api.model
    def _audit_user_is_manager(self):
        return self.env.user.has_group("xb_audit_trail.group_xb_audit_manager")

    @api.model
    def _audit_filter_logs_by_record_access(self, logs):
        allowed = self.browse()
        for log in logs:
            if not log.model_name or not log.res_id:
                continue
            try:
                record = self.env[log.model_name].browse(log.res_id)
                if record.exists():
                    record.check_access_rule("read")
                    allowed |= log
            except Exception:
                continue
        return allowed

    @api.model
    def search_audit_logs(
        self,
        user_id=None,
        model_name=None,
        res_id=None,
        method=None,
        date_from=None,
        date_to=None,
        limit=50,
    ):
        domain = []
        if user_id:
            domain.append(("user_id", "=", user_id))
        if model_name:
            domain.append(("model_name", "=", model_name))
        if res_id:
            domain.append(("res_id", "=", res_id))
        if method:
            domain.append(("method", "=", method))
        if date_from:
            domain.append(("create_date", ">=", date_from))
        if date_to:
            domain.append(("create_date", "<=", date_to))

        limit = min(int(limit or 50), 200)
        if self._audit_user_is_manager():
            logs = self.sudo().search(domain, limit=limit, order="create_date desc")
        else:
            logs = self._audit_filter_logs_by_record_access(
                self.sudo().search(domain, limit=limit * 3, order="create_date desc")
            )[:limit]

        rows = []
        for log in logs:
            row = {
                "log_id": log.id,
                "timestamp": fields.Datetime.to_string(log.create_date),
                "method": log.method,
                "model": log.model_name,
                "res_id": log.res_id,
                "record": log.res_name,
                "user": log.user_id.name,
                "user_id": log.user_id.id,
                "ip": log.ip_address or "",
                "changes": [
                    {
                        "field": line.field_description or line.field_name,
                        "old": line.old_value,
                        "new": line.new_value,
                    }
                    for line in log.line_ids
                ],
            }
            rows.append(row)
        return {
            "count": len(rows),
            "entries": rows,
            "scope": "manager" if self._audit_user_is_manager() else "record_acl",
        }

    @api.model
    def format_audit_payload(self, payload):
        return json.dumps(payload, ensure_ascii=False, indent=2)


class XbAuditLogLine(models.Model):
    _name = "xb.audit.log.line"
    _description = "XB Audit Log Line"

    log_id = fields.Many2one("xb.audit.log", required=True, ondelete="cascade", index=True)
    field_id = fields.Many2one("ir.model.fields", ondelete="set null")
    field_name = fields.Char()
    field_description = fields.Char()
    old_value = fields.Text()
    new_value = fields.Text()

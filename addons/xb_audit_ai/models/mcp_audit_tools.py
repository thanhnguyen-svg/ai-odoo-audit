# -*- coding: utf-8 -*-
"""MCP tools exposing audit trail data to xb_ai agents."""

from odoo import _, api, models
from odoo.exceptions import UserError

from odoo.addons.xb_mcp.core.tool import mcp_tool


def _safe_int(value):
    if value in (None, False, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class AuditMcpToolsMixin(models.AbstractModel):
    _inherit = "xb_mcp.mixin"

    @api.model
    @mcp_tool(
        name="audit_get_timeline",
        description=(
            "Return structured audit timeline for one record (who changed what, when). "
            "Respects record read access for non-managers."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "model_name": {"type": "string", "description": "Technical model name, e.g. sale.order"},
                "res_id": {"type": "integer"},
                "limit": {"type": "integer", "default": 100},
                "date_from": {"type": "string", "description": "ISO datetime UTC"},
                "date_to": {"type": "string", "description": "ISO datetime UTC"},
            },
            "required": ["model_name", "res_id"],
        },
        category="read",
        registry="odoo",
    )
    def _mcp_audit_get_timeline(
        self, model_name=None, res_id=None, limit=100, date_from=None, date_to=None
    ):
        res_id = _safe_int(res_id)
        if not model_name or not res_id:
            raise UserError(_("model_name and res_id are required."))
        payload = self.env["xb.audit.rule"].get_timeline(
            model_name, res_id, limit=limit or 100, date_from=date_from, date_to=date_to
        )
        text = self.env["xb.audit.log"].format_audit_payload(payload)
        return {"text": text, **payload}

    @api.model
    @mcp_tool(
        name="audit_search_logs",
        description=(
            "Search audit logs by user, model, record, method, or date range. "
            "Regular users only see logs for records they can read; Audit Managers see all."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "user_id": {"type": "integer"},
                "model_name": {"type": "string"},
                "res_id": {"type": "integer"},
                "method": {
                    "type": "string",
                    "enum": [
                        "create", "read", "write", "unlink",
                        "view", "print", "export", "import", "archive",
                    ],
                },
                "date_from": {"type": "string"},
                "date_to": {"type": "string"},
                "limit": {"type": "integer", "default": 50},
            },
        },
        category="read",
        registry="odoo",
    )
    def _mcp_audit_search_logs(
        self,
        user_id=None,
        model_name=None,
        res_id=None,
        method=None,
        date_from=None,
        date_to=None,
        limit=50,
    ):
        payload = self.env["xb.audit.log"].search_audit_logs(
            user_id=_safe_int(user_id),
            model_name=model_name or None,
            res_id=_safe_int(res_id),
            method=method or None,
            date_from=date_from or None,
            date_to=date_to or None,
            limit=limit or 50,
        )
        text = self.env["xb.audit.log"].format_audit_payload(payload)
        return {"text": text, **payload}

    @api.model
    @mcp_tool(
        name="audit_find_record",
        description=(
            "Find records by display name (ilike) on a model, to resolve questions like "
            "'order ABC' before fetching audit timeline."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "model_name": {"type": "string"},
                "search_term": {"type": "string"},
                "limit": {"type": "integer", "default": 10},
            },
            "required": ["model_name", "search_term"],
        },
        category="read",
        registry="odoo",
    )
    def _mcp_audit_find_record(self, model_name=None, search_term=None, limit=10):
        if not model_name or not search_term:
            raise UserError(_("model_name and search_term are required."))
        Model = self.env[model_name]
        Model.check_access_rights("read")
        limit = min(int(limit or 10), 25)
        records = Model.search([("display_name", "ilike", search_term)], limit=limit)
        rows = [
            {"model": model_name, "res_id": rec.id, "display_name": rec.display_name}
            for rec in records
        ]
        payload = {"count": len(rows), "records": rows}
        text = self.env["xb.audit.log"].format_audit_payload(payload)
        return {"text": text, **payload}

    @api.model
    @mcp_tool(
        name="audit_dashboard_stats",
        description="Summary audit volume for today: counts, top users, top models.",
        input_schema={"type": "object", "properties": {}},
        category="read",
        registry="odoo",
    )
    def _mcp_audit_dashboard_stats(self):
        payload = self.env["xb.audit.rule"].get_dashboard_data()
        text = self.env["xb.audit.log"].format_audit_payload(payload)
        return {"text": text, **payload}

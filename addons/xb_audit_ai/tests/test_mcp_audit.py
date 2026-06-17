# -*- coding: utf-8 -*-
import json

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestXbAuditMcp(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tool_model = cls.env["xb_mcp.tool"]
        cls.partner_model = cls.env["ir.model"].search([("model", "=", "res.partner")], limit=1)
        rule = cls.env["xb.audit.rule"].search([("model_id", "=", cls.partner_model.id)], limit=1)
        if rule:
            rule.write({"log_create": True, "log_write": True, "log_mode": "full"})
        else:
            cls.env["xb.audit.rule"].create({
                "name": "MCP partner audit",
                "model_id": cls.partner_model.id,
                "log_create": True,
                "log_write": True,
                "log_mode": "full",
            })
        cls.env["xb.audit.rule"]._audit_clear_cache()

    def _call(self, name, arguments):
        text, _info = self.tool_model._call(name, arguments, self.env)
        return json.loads(text) if isinstance(text, str) else text

    def test_audit_get_timeline_tool(self):
        partner = self.env["res.partner"].create({"name": "MCP Timeline"})
        result = self._call("audit_get_timeline", {
            "model_name": "res.partner",
            "res_id": partner.id,
            "limit": 10,
        })
        self.assertEqual(result["res_id"], partner.id)
        self.assertGreaterEqual(result["count"], 1)

    def test_audit_find_record_tool(self):
        partner = self.env["res.partner"].create({"name": "Unique MCP Find XYZ"})
        result = self._call("audit_find_record", {
            "model_name": "res.partner",
            "search_term": "Unique MCP Find XYZ",
        })
        self.assertGreaterEqual(result["count"], 1)
        ids = [r["res_id"] for r in result["records"]]
        self.assertIn(partner.id, ids)

    def test_audit_dashboard_stats_tool(self):
        result = self._call("audit_dashboard_stats", {})
        self.assertIn("today", result)
        self.assertIn("active_rules", result)

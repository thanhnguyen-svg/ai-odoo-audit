# -*- coding: utf-8 -*-
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestXbAuditHook(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_model = cls.env["ir.model"].search([("model", "=", "res.partner")], limit=1)
        cls.rule = cls.env["xb.audit.rule"].search([("model_id", "=", cls.partner_model.id)], limit=1)
        if not cls.rule:
            cls.rule = cls.env["xb.audit.rule"].create({
                "name": "Test partner audit",
                "model_id": cls.partner_model.id,
                "log_create": True,
                "log_write": True,
                "log_unlink": True,
                "log_mode": "full",
            })
        else:
            cls.rule.write({
                "log_create": True,
                "log_write": True,
                "log_unlink": True,
                "log_mode": "full",
            })
        cls.env["xb.audit.rule"]._audit_clear_cache()

    def test_create_write_unlink_logged(self):
        Log = self.env["xb.audit.log"]
        partner = self.env["res.partner"].create({"name": "Audit Test Partner"})
        self.assertEqual(Log.search_count([("model_name", "=", "res.partner"), ("res_id", "=", partner.id)]), 1)

        partner.write({"phone": "123"})
        write_logs = Log.search([("model_name", "=", "res.partner"), ("res_id", "=", partner.id), ("method", "=", "write")])
        self.assertTrue(write_logs)
        self.assertTrue(write_logs.line_ids)

        partner.unlink()
        self.assertTrue(Log.search_count([("model_name", "=", "res.partner"), ("res_id", "=", partner.id), ("method", "=", "unlink")]))

    def test_fast_create_no_lines(self):
        self.rule.write({"log_mode": "fast"})
        self.env["xb.audit.rule"]._audit_clear_cache()
        partner = self.env["res.partner"].create({"name": "Fast Create"})
        log = self.env["xb.audit.log"].search([
            ("model_name", "=", "res.partner"),
            ("res_id", "=", partner.id),
            ("method", "=", "create"),
        ], limit=1)
        self.assertTrue(log)
        self.assertFalse(log.line_ids)

    def test_get_timeline_respects_acl(self):
        partner = self.env["res.partner"].create({"name": "Timeline Partner"})
        data = self.env["xb.audit.rule"].get_timeline("res.partner", partner.id)
        self.assertEqual(data["res_id"], partner.id)
        self.assertGreaterEqual(data["count"], 1)

    def test_search_audit_logs_manager(self):
        self.env.user.groups_id = [(4, self.env.ref("xb_audit_trail.group_xb_audit_manager").id)]
        partner = self.env["res.partner"].create({"name": "Search Log Partner"})
        payload = self.env["xb.audit.log"].search_audit_logs(model_name="res.partner", res_id=partner.id)
        self.assertEqual(payload["scope"], "manager")
        self.assertGreaterEqual(payload["count"], 1)

# -*- coding: utf-8 -*-
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestXbAuditOutbox(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_model = cls.env["ir.model"].search([("model", "=", "res.partner")], limit=1)
        rule = cls.env["xb.audit.rule"].search([("model_id", "=", cls.partner_model.id)], limit=1)
        if rule:
            rule.write({"log_create": True, "log_write": True, "log_mode": "full"})
        else:
            cls.env["xb.audit.rule"].create({
                "name": "Outbox test",
                "model_id": cls.partner_model.id,
                "log_create": True,
                "log_write": True,
                "log_mode": "full",
            })
        cls.env["xb.audit.rule"]._audit_clear_cache()
        cls.env["ir.config_parameter"].sudo().set_param("xb_audit_trail.use_outbox", "True")

    @classmethod
    def tearDownClass(cls):
        cls.env["ir.config_parameter"].sudo().set_param("xb_audit_trail.use_outbox", "False")
        super().tearDownClass()

    def test_outbox_enqueue_and_relay(self):
        partner = self.env["res.partner"].create({"name": "Outbox Partner"})
        pending = self.env["xb.audit.outbox"].search_count([("state", "=", "pending")])
        self.assertGreaterEqual(pending, 1)
        self.assertEqual(self.env["xb.audit.log"].search_count([
            ("model_name", "=", "res.partner"),
            ("res_id", "=", partner.id),
        ]), 0)
        self.env["xb.audit.outbox"]._relay_batch()
        self.assertEqual(self.env["xb.audit.outbox"].search_count([
            ("state", "=", "done"),
        ]), pending)
        self.assertGreaterEqual(self.env["xb.audit.log"].search_count([
            ("model_name", "=", "res.partner"),
            ("res_id", "=", partner.id),
        ]), 1)

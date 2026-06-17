# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models


class XbAuditRetention(models.Model):
    _name = "xb.audit.retention"
    _description = "XB Audit Retention Policy"

    name = fields.Char(default="Default retention", required=True)
    days = fields.Integer(default=90, required=True)
    active = fields.Boolean(default=True)

    @api.model
    def _cron_purge_old_logs(self):
        policy = self.search([("active", "=", True)], limit=1)
        if not policy or policy.days <= 0:
            return
        cutoff = fields.Datetime.now() - timedelta(days=policy.days)
        logs = self.env["xb.audit.log"].sudo().search([("create_date", "<", cutoff)])
        logs.unlink()

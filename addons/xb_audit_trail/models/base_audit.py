# -*- coding: utf-8 -*-
from odoo import api, models

AUDIT_MODELS = (
    "xb.audit.rule",
    "xb.audit.log",
    "xb.audit.log.line",
    "xb.audit.retention",
    "xb.audit.http.session",
    "xb.audit.http.request",
    "xb.audit.outbox",
)


class Base(models.AbstractModel):
    _inherit = "base"

    def _xb_audit_enabled(self):
        env = self.env
        if not env.registry.ready:
            return False
        if env.context.get("xb_audit_skip"):
            return False
        if self._name in AUDIT_MODELS:
            return False
        if self._transient or self._abstract:
            return False
        return True

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if self._xb_audit_enabled():
            self.env["xb.audit.rule"]._audit_log_simple(
                self._name, "create", records.with_context(xb_audit_skip=True)
            )
        return records

    def write(self, vals):
        snapshot = None
        enabled = self._xb_audit_enabled()
        if enabled:
            snapshot = self.env["xb.audit.rule"]._audit_snapshot(
                self._name, self.with_context(xb_audit_skip=True), vals
            )
        res = super().write(vals)
        if enabled and snapshot:
            self.env["xb.audit.rule"]._audit_log_write(
                self._name, self.with_context(xb_audit_skip=True), snapshot
            )
        return res

    def unlink(self):
        if self._xb_audit_enabled():
            recs = self.exists().with_context(xb_audit_skip=True)
            self.env["xb.audit.rule"]._audit_log_simple(self._name, "unlink", recs)
        return super().unlink()

    def read(self, fields=None, load="_classic_read"):
        res = super().read(fields=fields, load=load)
        if self._xb_audit_enabled():
            rule_model = self.env["xb.audit.rule"]
            if rule_model._audit_get_rules(self._name, "read"):
                rule_model._audit_log_simple(
                    self._name, "read", self.with_context(xb_audit_skip=True)
                )
        return res

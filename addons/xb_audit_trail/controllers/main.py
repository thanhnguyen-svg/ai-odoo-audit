# -*- coding: utf-8 -*-

from odoo import http
from odoo.http import request


class XbAuditUiController(http.Controller):

    @http.route("/xb_audit/log_ui_event", type="json", auth="user")
    def log_ui_event(self, model, res_id, method):
        return request.env["xb.audit.rule"].log_ui_event(model, int(res_id), method)

    @http.route("/xb_audit/health", type="http", auth="none", methods=["GET"], csrf=False)
    def health(self):
        payload = {"status": "ok", "module": "xb_audit_trail"}
        if request.db:
            icp = request.env["ir.config_parameter"].sudo()
            payload["use_outbox"] = icp.get_param("xb_audit_trail.use_outbox") == "True"
            payload["active_rules"] = request.env["xb.audit.rule"].sudo().search_count([("active", "=", True)])
            if payload["use_outbox"]:
                payload["outbox"] = request.env["xb.audit.outbox"].sudo().outbox_stats()
        return request.make_json_response(payload)

# -*- coding: utf-8 -*-
from psycopg2.extensions import AsIs

from odoo import api, fields, models
from odoo.http import request


class XbAuditHttpSession(models.Model):
    _name = "xb.audit.http.session"
    _description = "XB Audit HTTP Session"
    _order = "create_date desc"

    name = fields.Char("Session ID", index=True)
    user_id = fields.Many2one("res.users", index=True)
    request_ids = fields.One2many("xb.audit.http.request", "http_session_id")

    @api.model
    def current_http_session(self):
        if not request:
            return False
        httpsession = request.session
        if not httpsession:
            return False
        existing = self.sudo().search(
            [("name", "=", httpsession.sid), ("user_id", "=", request.uid)],
            limit=1,
        )
        if existing:
            return existing.id
        session = self.sudo().create({"name": httpsession.sid, "user_id": request.uid})
        httpsession.xb_audit_http_session_id = session.id
        return session.id


class XbAuditHttpRequest(models.Model):
    _name = "xb.audit.http.request"
    _description = "XB Audit HTTP Request"
    _order = "create_date desc"

    name = fields.Char("Path")
    root_url = fields.Char()
    user_id = fields.Many2one("res.users")
    http_session_id = fields.Many2one("xb.audit.http.session", index=True)
    log_ids = fields.One2many("xb.audit.log", "http_request_id")

    @api.model
    def current_http_request(self):
        if not request:
            return False
        httprequest = request.httprequest
        if not httprequest:
            return False
        if hasattr(httprequest, "xb_audit_http_request_id"):
            self.env.cr.execute(
                "SELECT id FROM %s WHERE id = %s",
                (AsIs(self._table), httprequest.xb_audit_http_request_id),
            )
            if self.env.cr.fetchone():
                return httprequest.xb_audit_http_request_id
        vals = {
            "name": httprequest.path,
            "root_url": httprequest.url_root,
            "user_id": request.uid,
            "http_session_id": self.env["xb.audit.http.session"].current_http_session(),
        }
        req = self.sudo().create(vals)
        httprequest.xb_audit_http_request_id = req.id
        return req.id

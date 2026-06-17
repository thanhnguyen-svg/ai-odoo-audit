# -*- coding: utf-8 -*-
import hashlib
import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

OUTBOX_PARAM = "xb_audit_trail.use_outbox"
RELAY_BATCH = 500
MAX_RETRIES = 5


class XbAuditOutbox(models.Model):
    _name = "xb.audit.outbox"
    _description = "XB Audit Transactional Outbox"
    _order = "id"

    idempotency_key = fields.Char(required=True, index=True)
    state = fields.Selection(
        [
            ("pending", "Pending"),
            ("processing", "Processing"),
            ("done", "Done"),
            ("dead", "Dead"),
        ],
        default="pending",
        required=True,
        index=True,
    )
    payload = fields.Json(required=True)
    retry_count = fields.Integer(default=0)
    last_error = fields.Text()
    log_id = fields.Many2one("xb.audit.log", ondelete="set null", index=True)
    processed_at = fields.Datetime()

    _sql_constraints = [
        ("idempotency_key_uniq", "unique(idempotency_key)", "Duplicate outbox event."),
    ]

    @api.model
    def _use_outbox_enabled(self):
        return self.env["ir.config_parameter"].sudo().get_param(OUTBOX_PARAM) == "True"

    @api.model
    def _transaction_key(self):
        self.env.cr.execute("SELECT txid_current()")
        return str(self.env.cr.fetchone()[0])

    @api.model
    def _make_idempotency_key(self, log_vals, line_vals=None):
        base = "|".join(
            str(log_vals.get(k, ""))
            for k in (
                "rule_id", "model_name", "res_id", "method", "user_id",
                "http_request_id", "http_session_id",
            )
        )
        if line_vals:
            parts = sorted(
                f"{line.get('field_name')}:{line.get('old_value')}->{line.get('new_value')}"
                for line in line_vals
            )
            base = f"{base}|{'|'.join(parts)}"
        digest = hashlib.sha256(base.encode()).hexdigest()[:32]
        return f"{self._transaction_key()}:{digest}"

    @api.model
    def enqueue_rows(self, rows):
        Outbox = self.sudo()
        for row in rows:
            row = dict(row)
            line_vals = row.pop("line_ids", None)
            payload = {"log": row}
            if line_vals:
                payload["lines"] = line_vals
            key = self._make_idempotency_key(row, line_vals)
            try:
                with self.env.cr.savepoint():
                    Outbox.create({
                        "idempotency_key": key,
                        "payload": payload,
                    })
            except Exception:
                _logger.debug("xb_audit outbox skip duplicate %s", key)

    @api.model
    def enqueue_payload(self, log_vals, line_vals):
        self.enqueue_rows([{**log_vals, "line_ids": line_vals}])

    @api.model
    def _cron_relay_outbox(self):
        if not self._use_outbox_enabled():
            return
        self.relay_pending_batch(RELAY_BATCH)

    @api.model
    def relay_pending_batch(self, limit=RELAY_BATCH):
        pending = self.sudo().search([("state", "=", "pending")], limit=limit, order="id")
        done = 0
        for rec in pending:
            try:
                with self.env.cr.savepoint():
                    rec.write({"state": "processing"})
                    rec._relay_one()
                done += 1
            except Exception as exc:
                with self.env.cr.savepoint():
                    rec._relay_failed(str(exc))
        return done

    @api.model
    def _relay_batch(self, limit=RELAY_BATCH):
        pending = self.sudo().search([("state", "=", "pending")], limit=limit, order="id")
        for rec in pending:
            try:
                with self.env.cr.savepoint():
                    rec.write({"state": "processing"})
                    rec._relay_one()
            except Exception as exc:
                rec._relay_failed(str(exc))
        return len(pending)

    def _relay_one(self):
        self.ensure_one()
        if self.state == "done" and self.log_id:
            return
        payload = self.payload or {}
        log_vals = dict(payload.get("log") or {})
        line_vals = list(payload.get("lines") or [])
        Log = self.env["xb.audit.log"].sudo().with_context(xb_audit_skip=True)
        Line = self.env["xb.audit.log.line"].sudo().with_context(xb_audit_skip=True)
        log = Log.create(log_vals)
        if line_vals:
            for line in line_vals:
                line["log_id"] = log.id
            Line.create(line_vals)
        self.sudo().write({
            "state": "done",
            "log_id": log.id,
            "processed_at": fields.Datetime.now(),
            "last_error": False,
        })

    def _relay_failed(self, message):
        self.ensure_one()
        retries = self.retry_count + 1
        state = "dead" if retries >= MAX_RETRIES else "pending"
        self.sudo().write({
            "state": state,
            "retry_count": retries,
            "last_error": message[:2000],
        })
        _logger.warning("xb_audit outbox %s relay failed (%s): %s", self.id, retries, message)

    @api.model
    def outbox_stats(self):
        data = self.read_group([], ["state"], ["state"])
        return {row["state"]: row["state_count"] for row in data}

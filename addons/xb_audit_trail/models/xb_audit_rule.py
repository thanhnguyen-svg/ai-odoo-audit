# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models, tools, _
from odoo.exceptions import AccessError

AUDIT_MODELS = ("xb.audit.rule", "xb.audit.log", "xb.audit.log.line", "xb.audit.retention",
                "xb.audit.http.session", "xb.audit.http.request", "xb.audit.outbox")

METHOD_FLAG = {
    "create": "log_create",
    "read": "log_read",
    "write": "log_write",
    "unlink": "log_unlink",
}


class XbAuditRule(models.Model):
    _name = "xb.audit.rule"
    _description = "XB Audit Rule"
    _order = "name"

    name = fields.Char(required=True)
    model_id = fields.Many2one("ir.model", required=True, ondelete="cascade", index=True)
    model_name = fields.Char(related="model_id.model", store=True, index=True)

    log_create = fields.Boolean(default=True)
    log_read = fields.Boolean(default=False)
    log_write = fields.Boolean(default=True)
    log_unlink = fields.Boolean(default=True)

    log_mode = fields.Selection(
        [("fast", "Fast (header only on create)"), ("full", "Full (field lines)")],
        default="fast",
        required=True,
    )

    track_view = fields.Boolean(string="Track Form View", default=False)
    track_print = fields.Boolean(default=False)
    track_export = fields.Boolean(default=False)
    track_import = fields.Boolean(default=False)
    track_archive = fields.Boolean(default=False)

    field_ids = fields.Many2many(
        "ir.model.fields",
        string="Tracked Fields",
        domain="[('model_id', '=', model_id)]",
    )
    group_id = fields.Many2one("res.groups", string="Restrict to Group")
    active = fields.Boolean(default=True)
    log_count = fields.Integer(compute="_compute_log_count")

    _sql_constraints = [
        ("model_uniq", "unique(model_id)", "One rule per model."),
    ]

    def _compute_log_count(self):
        Log = self.env["xb.audit.log"]
        for rule in self:
            rule.log_count = Log.search_count([("rule_id", "=", rule.id)]) if rule.id else 0

    @api.model
    @tools.ormcache("model_name")
    def _audit_rule_ids_for_model(self, model_name):
        return self.sudo().search([("model_name", "=", model_name)]).ids

    @api.model
    def _audit_clear_cache(self):
        self.env.registry.clear_cache()

    @api.model_create_multi
    def create(self, vals_list):
        rules = super().create(vals_list)
        self._audit_clear_cache()
        return rules

    def write(self, vals):
        res = super().write(vals)
        self._audit_clear_cache()
        return res

    def unlink(self):
        res = super().unlink()
        self._audit_clear_cache()
        return res

    @api.model
    def _audit_get_rules(self, model_name, method):
        ids = self._audit_rule_ids_for_model(model_name)
        if not ids:
            return self.sudo().browse()
        rules = self.sudo().browse(ids).exists().filtered("active")
        flag = METHOD_FLAG[method]
        user_groups = set(self.env.user.groups_id.ids)
        return rules.filtered(
            lambda r: r[flag] and (not r.group_id or r.group_id.id in user_groups)
        )

    @api.model
    def _audit_request_info(self):
        info = {
            "ip_address": "",
            "user_agent": "",
            "browser": "",
            "http_session_id": False,
            "http_request_id": False,
        }
        try:
            from odoo.http import request
            if not request:
                return info
            httpreq = getattr(request, "httprequest", None)
            if httpreq:
                xff = httpreq.headers.get("X-Forwarded-For", "")
                info["ip_address"] = (xff.split(",")[0].strip() if xff else "") or httpreq.remote_addr or ""
                ua = (httpreq.headers.get("User-Agent") or "")[:512]
                info["user_agent"] = ua
            HttpRequest = self.env["xb.audit.http.request"].sudo()
            info["http_request_id"] = HttpRequest.current_http_request() or False
            if info["http_request_id"]:
                info["http_session_id"] = HttpRequest.browse(info["http_request_id"]).http_session_id.id
        except Exception:
            pass
        return info

    @api.model
    def _audit_format_value(self, record, field_name):
        field = record._fields.get(field_name)
        if not field:
            return ""
        try:
            value = record[field_name]
        except Exception:
            return ""
        if field.type == "many2one":
            return value.display_name or "" if value else ""
        if field.type in ("many2many", "one2many"):
            return ", ".join(value.mapped("display_name")) if value else ""
        if value in (False, None) and field.type != "boolean":
            return ""
        return str(value)

    @api.model
    def _audit_use_outbox(self):
        return self.env["xb.audit.outbox"]._use_outbox_enabled()

    @api.model
    def _audit_dispatch_rows(self, rows):
        if not rows:
            return
        if self._audit_use_outbox():
            self.env["xb.audit.outbox"].sudo().enqueue_rows(rows)
            return
        self.env["xb.audit.log"].sudo().with_context(xb_audit_skip=True).create(rows)

    @api.model
    def _audit_dispatch_log_lines(self, log_vals, line_vals):
        if self._audit_use_outbox():
            self.env["xb.audit.outbox"].sudo().enqueue_payload(log_vals, line_vals)
            return
        Log = self.env["xb.audit.log"].sudo().with_context(xb_audit_skip=True)
        Line = self.env["xb.audit.log.line"].sudo().with_context(xb_audit_skip=True)
        log = Log.create(log_vals)
        if line_vals:
            for line in line_vals:
                line["log_id"] = log.id
            Line.create(line_vals)

    @api.model
    def _audit_log_simple(self, model_name, method, records):
        rules = self._audit_get_rules(model_name, method)
        if not rules or not records:
            return
        model = self.env["ir.model"].sudo()._get(model_name)
        req = self._audit_request_info()
        rows = []
        for rule in rules:
            for rec in records:
                rows.append({
                    "rule_id": rule.id,
                    "model_id": model.id,
                    "model_name": model_name,
                    "res_id": rec.id,
                    "res_name": rec.display_name,
                    "method": method,
                    "user_id": self.env.uid,
                    **req,
                })
        self._audit_dispatch_rows(rows)

    @api.model
    def _audit_snapshot(self, model_name, records, vals):
        rules = self._audit_get_rules(model_name, "write")
        if not rules:
            return None
        candidates = set(vals.keys())
        track_all = any(not rule.field_ids for rule in rules)
        tracked = set()
        for rule in rules:
            tracked |= set(rule.field_ids.mapped("name"))
        watch = candidates if track_all else (candidates & tracked)
        watch = {f for f in watch if f in records._fields}
        if not watch:
            return None
        old = {}
        for rec in records:
            old[rec.id] = {f: self._audit_format_value(rec, f) for f in watch}
        return {"rules": rules, "watch": watch, "old": old}

    @api.model
    def _audit_log_write(self, model_name, records, snapshot):
        if not snapshot:
            return
        IrField = self.env["ir.model.fields"].sudo()
        model = self.env["ir.model"].sudo()._get(model_name)
        req = self._audit_request_info()
        for rule in snapshot["rules"]:
            if rule.log_mode == "fast":
                self._audit_log_simple(model_name, "write", records)
                continue
            tracked = set(rule.field_ids.mapped("name")) if rule.field_ids else None
            for rec in records:
                old_vals = snapshot["old"].get(rec.id, {})
                changes = []
                for fname, oldv in old_vals.items():
                    if tracked is not None and fname not in tracked:
                        continue
                    newv = self._audit_format_value(rec, fname)
                    if str(newv) != str(oldv):
                        changes.append((fname, oldv, newv))
                if not changes:
                    continue
                log_vals = {
                    "rule_id": rule.id,
                    "model_id": model.id,
                    "model_name": model_name,
                    "res_id": rec.id,
                    "res_name": rec.display_name,
                    "method": "write",
                    "user_id": self.env.uid,
                    **req,
                }
                line_vals = [
                    {
                        "field_id": IrField._get(model_name, fname).id if IrField._get(model_name, fname) else False,
                        "field_name": fname,
                        "field_description": fname,
                        "old_value": oldv,
                        "new_value": newv,
                    }
                    for fname, oldv, newv in changes
                ]
                self._audit_dispatch_log_lines(log_vals, line_vals)

    @api.model
    def get_analytics_dashboard(self, period_days=30):
        """Rich analytics payload for OWL dashboard (charts + KPIs)."""
        period_days = max(1, min(int(period_days or 30), 365))
        Log = self.env["xb.audit.log"].sudo()
        Rule = self.sudo()
        tz_name = self.env.user.tz or "UTC"
        tz = pytz.timezone(tz_name)
        now_local = datetime.now(tz)
        today_start_local = datetime.combine(now_local.date(), time.min)
        today_start = tz.localize(today_start_local).astimezone(pytz.UTC).replace(tzinfo=None)
        period_start = today_start - timedelta(days=period_days - 1)
        prev_start = period_start - timedelta(days=period_days)
        domain_period = [("create_date", ">=", period_start)]
        domain_prev = [("create_date", ">=", prev_start), ("create_date", "<", period_start)]

        def _count(domain):
            return Log.search_count(domain)

        total = _count([])
        today = _count([("create_date", ">=", today_start)])
        period_count = _count(domain_period)
        prev_count = _count(domain_prev)
        change_pct = round(
            100 * (period_count - prev_count) / prev_count, 1
        ) if prev_count else None

        lines = self.env["xb.audit.log.line"].sudo().search_count(
            [("log_id.create_date", ">=", period_start)]
        )

        method_rows = Log.read_group(
            domain_period, ["method"], ["method"], orderby="method_count desc",
        )
        method_labels = dict(Log._fields["method"].selection)
        by_method = [
            {
                "method": row["method"],
                "label": method_labels.get(row["method"], row["method"]),
                "count": row["method_count"],
            }
            for row in method_rows if row.get("method")
        ]

        self.env.cr.execute(
            """
            SELECT (create_date AT TIME ZONE 'UTC' AT TIME ZONE %s)::date AS day,
                   COUNT(*)::int AS cnt
            FROM xb_audit_log
            WHERE create_date >= %s
            GROUP BY 1
            ORDER BY 1
            """,
            (tz_name, period_start),
        )
        trend_map = {row[0].strftime("%Y-%m-%d"): row[1] for row in self.env.cr.fetchall()}

        trend = []
        for i in range(period_days):
            day = (today_start_local.date() - timedelta(days=period_days - 1 - i))
            key = day.strftime("%Y-%m-%d")
            trend.append({"date": key, "label": day.strftime("%d/%m"), "count": trend_map.get(key, 0)})

        top_users = Log.read_group(
            domain_period, ["user_id"], ["user_id"],
            limit=10, orderby="user_id_count desc",
        )
        top_models = Log.read_group(
            domain_period, ["model_name"], ["model_name"],
            limit=10, orderby="model_name_count desc",
        )

        self.env.cr.execute(
            """
            SELECT EXTRACT(HOUR FROM create_date AT TIME ZONE 'UTC' AT TIME ZONE %s)::int AS hour,
                   COUNT(*)::int AS cnt
            FROM xb_audit_log
            WHERE create_date >= %s
            GROUP BY 1
            ORDER BY 1
            """,
            (tz_name, period_start),
        )
        hour_map = {row[0]: row[1] for row in self.env.cr.fetchall()}
        peak_hours = [{"hour": h, "label": f"{h:02d}:00", "count": hour_map.get(h, 0)} for h in range(24)]

        recent_logs = Log.search(domain_period, limit=15, order="create_date desc")
        recent = [
            {
                "id": log.id,
                "method": log.method,
                "method_label": method_labels.get(log.method, log.method),
                "model_name": log.model_name or "",
                "res_name": log.res_name or "",
                "user": log.user_id.name or "",
                "timestamp": fields.Datetime.to_string(log.create_date),
                "ip": log.ip_address or "",
            }
            for log in recent_logs
        ]

        rules = Rule.search([])
        active_rules = rules.filtered("active")
        outbox = None
        if "xb.audit.outbox" in self.env:
            Outbox = self.env["xb.audit.outbox"].sudo()
            use_outbox = Outbox._use_outbox_enabled()
            if use_outbox:
                stats = Outbox.outbox_stats()
                outbox = {
                    "enabled": True,
                    "pending": stats.get("pending", 0),
                    "done": stats.get("done", 0),
                    "dead": stats.get("dead", 0),
                }

        unique_users = Log.read_group(domain_period, ["user_id"], ["user_id"])
        unique_users_count = len([row for row in unique_users if row.get("user_id")])

        return {
            "period_days": period_days,
            "timezone": tz_name,
            "kpis": {
                "total": total,
                "today": today,
                "period": period_count,
                "prev_period": prev_count,
                "change_pct": change_pct,
                "lines": lines,
                "active_rules": len(active_rules),
                "models_tracked": len(set(active_rules.mapped("model_name"))),
                "unique_users": unique_users_count,
            },
            "by_method": by_method,
            "trend": trend,
            "top_users": [
                {"id": row["user_id"][0], "name": row["user_id"][1], "count": row["user_id_count"]}
                for row in top_users if row.get("user_id")
            ],
            "top_models": [
                {"name": row["model_name"] or "?", "count": row["model_name_count"]}
                for row in top_models if row.get("model_name")
            ],
            "peak_hours": peak_hours,
            "recent": recent,
            "outbox": outbox,
        }

    @api.model
    def get_dashboard_data(self, period_days=30):
        return self.get_analytics_dashboard(period_days=period_days)

    @api.model
    def seed_analytics_demo(self, days=30, daily_events=150):
        """Generate synthetic audit logs for dashboard demo (manager only)."""
        if not self.env.user.has_group("xb_audit_trail.group_xb_audit_manager"):
            raise AccessError(_("Only Audit Managers can generate demo data."))
        days = max(7, min(int(days or 30), 90))
        daily_events = max(20, min(int(daily_events or 150), 500))
        Log = self.env["xb.audit.log"].sudo().with_context(xb_audit_skip=True)
        Rule = self.sudo()
        rule = Rule.search([("active", "=", True)], limit=1)
        if not rule:
            rule = Rule.search([], limit=1)
        users = self.env["res.users"].sudo().search([("share", "=", False)], limit=8)
        if not users:
            users = self.env.user
        user_list = list(users)
        models = list(set(Rule.search([("active", "=", True)]).mapped("model_name"))) or [
            "res.partner", "sale.order", "xb.audit.log",
        ]
        methods = ["create", "write", "write", "write", "unlink", "read"]
        method_labels = dict(Log._fields["method"].selection)
        now = datetime.utcnow()
        batch = []
        import random
        rng = random.Random(42)
        for day_offset in range(days):
            day_base = now - timedelta(days=day_offset)
            for _ in range(daily_events):
                hour = rng.randint(7, 20)
                minute = rng.randint(0, 59)
                ts = day_base.replace(hour=hour, minute=minute, second=rng.randint(0, 59))
                user = rng.choice(user_list)
                model_name = rng.choice(models)
                method = rng.choice(methods)
                ir_model = self.env["ir.model"].sudo()._get(model_name)
                batch.append({
                    "rule_id": rule.id if rule else False,
                    "user_id": user.id,
                    "model_id": ir_model.id if ir_model else False,
                    "model_name": model_name,
                    "res_id": rng.randint(1, 50000),
                    "res_name": f"Demo/{model_name}/{rng.randint(1000, 9999)}",
                    "method": method,
                    "ip_address": f"10.0.{rng.randint(0, 255)}.{rng.randint(1, 254)}",
                    "create_date": ts,
                })
                if len(batch) >= 500:
                    Log.create(batch)
                    batch = []
        if batch:
            Log.create(batch)
        return {"created": days * daily_events, "days": days}

    @api.model
    def get_timeline(self, model_name, res_id, limit=100, date_from=None, date_to=None):
        Model = self.env[model_name]
        record = Model.browse(res_id)
        if not record.exists():
            return {"error": _("Record not found or no access."), "entries": []}
        record.check_access_rights("read")
        record.check_access_rule("read")

        domain = [("model_name", "=", model_name), ("res_id", "=", res_id)]
        if date_from:
            domain.append(("create_date", ">=", date_from))
        if date_to:
            domain.append(("create_date", "<=", date_to))

        logs = self.env["xb.audit.log"].search(domain, limit=limit, order="create_date desc")
        entries = []
        for log in logs:
            entry = {
                "log_id": log.id,
                "method": log.method,
                "user": log.user_id.name,
                "user_id": log.user_id.id,
                "timestamp": fields.Datetime.to_string(log.create_date),
                "ip": log.ip_address or "",
                "http_path": log.http_request_id.name or "",
                "session_id": log.http_session_id.name or "",
                "record": log.res_name,
                "changes": [],
            }
            for line in log.line_ids:
                entry["changes"].append({
                    "field": line.field_description or line.field_name,
                    "old": line.old_value,
                    "new": line.new_value,
                })
            entries.append(entry)
        return {
            "model": model_name,
            "res_id": res_id,
            "display_name": record.display_name,
            "count": len(entries),
            "entries": entries,
        }

    @api.model
    def is_model_tracked(self, model_name):
        return bool(self._audit_rule_ids_for_model(model_name))

    def action_view_logs(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Audit Logs"),
            "res_model": "xb.audit.log",
            "view_mode": "tree,form",
            "domain": [("rule_id", "=", self.id)],
            "context": {"create": False},
        }

    @api.model
    def log_ui_event(self, model_name, res_id, method):
        flag_map = {
            "view": "track_view",
            "print": "track_print",
            "export": "track_export",
            "import": "track_import",
            "archive": "track_archive",
        }
        flag = flag_map.get(method)
        if not flag:
            return False
        ids = self._audit_rule_ids_for_model(model_name)
        rules = self.sudo().browse(ids).exists().filtered(
            lambda r: r.active and r[flag]
        )
        if not rules:
            return False
        record = self.env[model_name].browse(res_id)
        if not record.exists():
            return False
        record.check_access_rule("read")
        model = self.env["ir.model"].sudo()._get(model_name)
        req = self._audit_request_info()
        rows = []
        for rule in rules:
            rows.append({
                "rule_id": rule.id,
                "model_id": model.id,
                "model_name": model_name,
                "res_id": record.id,
                "res_name": record.display_name,
                "method": method,
                "user_id": self.env.uid,
                **req,
            })
        self._audit_dispatch_rows(rows)
        return True

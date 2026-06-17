{
    "name": "XB Audit Trail",
    "summary": "Unified audit logging — FAST create, field-level write, retention",
    "version": "17.0.1.2.1",
    "category": "Tools",
    "license": "LGPL-3",
    "author": "XBoss CC1",
    "depends": ["base", "web", "bus"],
    "data": [
        "security/xb_audit_security.xml",
        "security/ir.model.access.csv",
        "data/retention_data.xml",
        "data/outbox_data.xml",
        "views/xb_audit_rule_views.xml",
        "views/xb_audit_log_views.xml",
        "views/xb_audit_dashboard_views.xml",
        "views/xb_audit_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "xb_audit_trail/static/src/dashboard/**/*",
            "xb_audit_trail/static/src/record/**/*",
        ]
    },
    "installable": True,
    "application": True,
}

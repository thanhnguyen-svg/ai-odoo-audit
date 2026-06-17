{
    "name": "XB Audit AI",
    "summary": "MCP audit tools, Audit Analyst agent, intelligence dashboard",
    "version": "17.0.1.0.0",
    "category": "Tools",
    "license": "LGPL-3",
    "author": "XBoss CC1",
    "depends": ["xb_audit_trail", "xb_mcp", "xb_ai"],
    "data": [
        "data/agent.xml",
        "views/intelligence_views.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "xb_audit_ai/static/src/intelligence/**/*",
        ]
    },
    "installable": True,
    "application": False,
}

#!/usr/bin/env python3
"""Static analysis of four audit modules for comparison report."""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

OCA_ROOT = Path(__file__).resolve().parents[2]

MODULES = {
    "oca": {
        "label": "OCA auditlog",
        "path": OCA_ROOT / "server-tools" / "auditlog",
        "vendor": "Odoo Community Association",
    },
    "inom": {
        "label": "InomERP Audit Trail",
        "path": OCA_ROOT / "inom_audit_trail",
        "vendor": "InomERP",
    },
    "top": {
        "label": "TopBusiness User Audit Log",
        "path": OCA_ROOT / "top_user_audit_log",
        "vendor": "TopBusiness",
    },
    "zehn": {
        "label": "Zehntech Advanced Audit Log",
        "path": OCA_ROOT / "zehntech_auditlogs",
        "vendor": "Zehntech Technologies",
    },
}


def read_manifest(path: Path) -> dict:
    text = (path / "__manifest__.py").read_text(encoding="utf-8")
    ver = re.search(r"['\"]version['\"]:\s*['\"]([^'\"]+)['\"]", text)
    lic = re.search(r"['\"]license['\"]:\s*['\"]([^'\"]+)['\"]", text)
    dep = re.search(r"['\"]depends['\"]:\s*\[([^\]]+)\]", text, re.S)
    return {
        "version": ver,
        "license": lic,
        "depends": dep,
    }


def py_stats(path: Path) -> dict:
    py_files = list(path.rglob("*.py"))
    py_files = [p for p in py_files if "static" not in p.parts]
    lines = 0
    has_tests = False
    broad_except = 0
    for p in py_files:
        if "tests" in p.parts:
            has_tests = True
        try:
            src = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        lines += len(src.splitlines())
        if "except Exception" in src or "broad-except" in src:
            broad_except += 1
    xml_files = len(list(path.rglob("*.xml")))
    js_files = len(list(path.rglob("*.js")))
    return {
        "py_files": len(py_files),
        "py_lines": lines,
        "xml_files": xml_files,
        "js_files": js_files,
        "has_tests": has_tests,
        "broad_except_files": broad_except,
    }


def feature_flags(path: Path) -> dict:
    joined = ""
    for p in path.rglob("*"):
        if p.suffix in {".py", ".xml", ".js", ".md", ".rst"} and p.is_file():
            try:
                joined += p.read_text(encoding="utf-8", errors="ignore")[:50000]
            except OSError:
                pass
    low = joined.lower()
    return {
        "crud_hook_base": "_inherit" in joined and "'base'" in joined or '"base"' in joined,
        "read_logging": "log_read" in joined or "track_view" in joined or "read(" in joined and "audit" in joined,
        "http_session": "http.session" in low or "http_session" in joined,
        "http_request": "http.request" in low or "http_request" in joined,
        "autovacuum_cron": "autovacuum" in low or "ir.cron" in joined,
        "field_level_lines": "log.line" in low or "change_line" in low,
        "dashboard_owl": "audit_dashboard" in joined or "owl" in joined and "dashboard" in low,
        "email_notification": "mail.template" in joined or "notify_on" in joined,
        "view_tracking_js": "form_open" in joined or "form_view_audit" in joined,
        "print_tracking": "report_print" in joined,
        "export_import": "track_export" in joined or "export" in joined and "audit" in joined,
        "archive_tracking": "archive" in joined and "audit" in joined,
        "ip_capture": "ip_address" in joined or "remote_addr" in joined,
        "rbac_groups": "res.groups" in joined and "security" in joined,
    }


def analyze():
    out = {}
    for key, meta in MODULES.items():
        path = meta["path"]
        mf = read_manifest(path)
        out[key] = {
            "label": meta["label"],
            "vendor": meta["vendor"],
            "path": str(path),
            "version": mf["version"].group(1) if mf["version"] else "?",
            "license": mf["license"].group(1) if mf["license"] else "?",
            "depends_raw": mf["depends"].group(1).strip() if mf["depends"] else "",
            **py_stats(path),
            "features": feature_flags(path),
        }
    return out


def main():
    out_dir = Path(__file__).resolve().parents[1] / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    data = analyze()
    (out_dir / "module_analysis.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()

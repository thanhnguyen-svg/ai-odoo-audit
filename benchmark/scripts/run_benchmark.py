#!/usr/bin/env python3
"""Benchmark CRUD audit overhead on res.partner — one Odoo 17, four databases."""
from __future__ import annotations

import json
import statistics
import time
import xmlrpc.client
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

URL = "http://127.0.0.1:8069"
USER = "admin"
PASSWORD = "admin"
MODEL = "res.partner"

SOLUTIONS = {
    "oca": {
        "label": "OCA auditlog",
        "db": "audit_oca",
        "rule_model": "auditlog.rule",
        "log_model": "auditlog.log",
        "log_line_model": "auditlog.log.line",
        "subscribe": True,
    },
    "inom": {
        "label": "InomERP Audit Trail",
        "db": "audit_inom",
        "rule_model": "inom.audit.trail.rule",
        "log_model": "inom.audit.trail.log",
        "log_line_model": "inom.audit.trail.log.line",
        "subscribe": False,
    },
    "top": {
        "label": "TopBusiness User Audit Log",
        "db": "audit_top",
        "rule_model": "top.user.audit.rule",
        "log_model": "top.user.audit.log",
        "log_line_model": "top.user.audit.log.line",
        "subscribe": False,
    },
    "zehn": {
        "label": "Zehntech Advanced Audit Log",
        "db": "audit_zehn",
        "rule_model": "auditlog.rule",
        "log_model": "auditlog.log",
        "log_line_model": "auditlog.log.line",
        "subscribe": True,
    },
}

BATCH_SIZES = [10, 100, 1000]
WRITE_ROUNDS = 3


@dataclass
class BenchResult:
    solution: str
    label: str
    db: str
    partner_model_id: int
    rule_id: int | None = None
    scenarios: dict = field(default_factory=dict)
    db_stats: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)


def odoo_connect(db: str):
    common = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/common", allow_none=True)
    uid = common.authenticate(db, USER, PASSWORD, {})
    if not uid:
        raise RuntimeError(f"Auth failed for db={db}")
    models = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/object", allow_none=True)
    return uid, models


def exec_m(models, db, uid, model, method, args=None, kwargs=None):
    return models.execute_kw(db, uid, PASSWORD, model, method, args or [], kwargs or {})


def partner_model_id(models, db, uid) -> int:
    ids = exec_m(models, db, uid, "ir.model", "search", [[("model", "=", MODEL)]])
    return ids[0]


def ensure_top_manager(models, db, uid):
    gids = exec_m(
        models,
        db,
        uid,
        "res.groups",
        "search",
        [[("name", "=", "Audit Log Manager")]],
        {"limit": 1},
    )
    if gids:
        exec_m(models, db, uid, "res.users", "write", [[uid], {"groups_id": [(4, gids[0])]}])


def setup_rule(cfg: dict, models, db, uid, model_id: int) -> int:
    rule_model = cfg["rule_model"]
    if rule_model == "top.user.audit.rule":
        ensure_top_manager(models, db, uid)
    existing = exec_m(
        models, db, uid, rule_model, "search", [[("model_id", "=", model_id)]], {"limit": 1}
    )
    vals = {
        "name": f"Bench {MODEL}",
        "model_id": model_id,
        "log_create": True,
        "log_write": True,
        "log_unlink": True,
        "log_read": False,
    }
    if rule_model == "auditlog.rule":
        vals["log_type"] = "fast"
    if rule_model == "top.user.audit.rule":
        vals = {
            "model_id": model_id,
            "track_create": True,
            "track_write": True,
            "track_unlink": True,
            "track_view": False,
            "track_print": False,
            "track_duplicate": False,
            "track_export": False,
            "track_import": False,
            "track_archive": True,
            "active": True,
        }
    if existing:
        exec_m(models, db, uid, rule_model, "write", [existing, vals])
        rule_id = existing[0]
    else:
        rule_id = exec_m(models, db, uid, rule_model, "create", [vals])
    if cfg.get("subscribe"):
        exec_m(models, db, uid, rule_model, "subscribe", [[rule_id]])
    return rule_id


def time_create(models, db, uid, n: int) -> tuple[float, list[int]]:
    t0 = time.perf_counter()
    ids = []
    for i in range(n):
        pid = exec_m(
            models,
            db,
            uid,
            MODEL,
            "create",
            [{"name": f"Bench Partner {i}-{time.time_ns()}", "email": f"b{i}@bench.local"}],
        )
        if isinstance(pid, list):
            pid = pid[0]
        ids.append(pid)
    return time.perf_counter() - t0, ids


def time_write(models, db, uid, ids: list[int], rounds: int = WRITE_ROUNDS) -> float:
    t0 = time.perf_counter()
    for r in range(rounds):
        for pid in ids:
            exec_m(models, db, uid, MODEL, "write", [[pid], {"phone": f"+{r}-{pid}"}])
    return time.perf_counter() - t0


def time_unlink(models, db, uid, ids: list[int]) -> float:
    t0 = time.perf_counter()
    exec_m(models, db, uid, MODEL, "unlink", [ids])
    return time.perf_counter() - t0


def count_logs(models, db, uid, cfg: dict) -> dict:
    log_model = cfg["log_model"]
    line_model = cfg["log_line_model"]
    return {
        "logs": exec_m(models, db, uid, log_model, "search_count", [[]]),
        "lines": exec_m(models, db, uid, line_model, "search_count", [[]]),
    }


def pg_table_sizes(db: str) -> dict:
    import subprocess

    sql = """
    SELECT relname, pg_total_relation_size(relid) AS bytes
    FROM pg_catalog.pg_statio_user_tables
    WHERE relname LIKE '%audit%' OR relname LIKE '%inom%' OR relname LIKE '%top_user%'
    ORDER BY bytes DESC LIMIT 20;
    """
    out = subprocess.run(
        [
            "docker",
            "exec",
            "audit-bench-pg",
            "psql",
            "-U",
            "odoo",
            "-d",
            db,
            "-t",
            "-A",
            "-F",
            "|",
            "-c",
            sql,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    sizes = {}
    for line in out.stdout.strip().splitlines():
        if "|" in line:
            name, b = line.split("|", 1)
            sizes[name.strip()] = int(b.strip())
    return sizes


def benchmark_solution(key: str, cfg: dict) -> BenchResult:
    db = cfg["db"]
    uid, models = odoo_connect(db)
    mid = partner_model_id(models, db, uid)
    res = BenchResult(solution=key, label=cfg["label"], db=db, partner_model_id=mid)
    try:
        res.rule_id = setup_rule(cfg, models, db, uid, mid)
    except Exception as e:
        res.errors.append(f"setup_rule: {e}")
        return res

    for n in BATCH_SIZES:
        try:
            create_s, ids = time_create(models, db, uid, n)
            write_s = time_write(models, db, uid, ids, rounds=2 if n >= 1000 else WRITE_ROUNDS)
            unlink_s = time_unlink(models, db, uid, ids)
            logs = count_logs(models, db, uid, cfg)
            res.scenarios[f"batch_{n}"] = {
                "create_count": n,
                "create_seconds": round(create_s, 4),
                "create_per_sec": round(n / create_s, 2) if create_s else 0,
                "write_seconds": round(write_s, 4),
                "unlink_seconds": round(unlink_s, 4),
                "logs_after": logs["logs"],
                "lines_after": logs["lines"],
            }
        except Exception as e:
            res.errors.append(f"batch_{n}: {e}")

    try:
        res.db_stats = pg_table_sizes(db)
    except Exception as e:
        res.errors.append(f"pg_sizes: {e}")
    return res


def main():
    out_dir = Path(__file__).resolve().parents[1] / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "odoo_version": "17.0",
        "url": URL,
        "model": MODEL,
        "batch_sizes": BATCH_SIZES,
        "solutions": {},
    }
    for key, cfg in SOLUTIONS.items():
        print(f"=== Benchmark {key} ({cfg['db']}) ===")
        try:
            payload["solutions"][key] = benchmark_solution(key, cfg).__dict__
        except Exception as e:
            payload["solutions"][key] = {"error": str(e), "label": cfg["label"]}
            print(f"ERROR: {e}")

    path = out_dir / "benchmark_results.json"
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()

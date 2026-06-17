#!/usr/bin/env python3
"""Scale benchmark: bulk create res.partner with audit ON (100k / 500k / 1M)."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import xmlrpc.client
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

URL = "http://127.0.0.1:8069"
USER = "admin"
PASSWORD = "admin"
MODEL = "res.partner"
NAME_PREFIX = "BenchScale"
CHUNK_SIZE = 100
SCALE_SIZES = [100_000, 500_000, 1_000_000]

SOLUTIONS = {
    "oca": {
        "label": "OCA auditlog",
        "db": "audit_oca",
        "rule_model": "auditlog.rule",
        "log_model": "auditlog.log",
        "log_line_model": "auditlog.log.line",
        "subscribe": True,
        "log_tables": ["auditlog_log", "auditlog_log_line"],
    },
    "inom": {
        "label": "InomERP Audit Trail",
        "db": "audit_inom",
        "rule_model": "inom.audit.trail.rule",
        "log_model": "inom.audit.trail.log",
        "log_line_model": "inom.audit.trail.log.line",
        "subscribe": False,
        "log_tables": ["inom_audit_trail_log", "inom_audit_trail_log_line"],
    },
    "top": {
        "label": "TopBusiness User Audit Log",
        "db": "audit_top",
        "rule_model": "top.user.audit.rule",
        "log_model": "top.user.audit.log",
        "log_line_model": "top.user.audit.log.line",
        "subscribe": False,
        "log_tables": ["top_user_audit_log", "top_user_audit_log_line"],
    },
    "zehn": {
        "label": "Zehntech Advanced Audit Log",
        "db": "audit_zehn",
        "rule_model": "auditlog.rule",
        "log_model": "auditlog.log",
        "log_line_model": "auditlog.log.line",
        "subscribe": True,
        "log_tables": ["auditlog_log", "auditlog_log_line"],
    },
    "xb": {
        "label": "XB Unified Audit Trail",
        "db": "audit_xb",
        "rule_model": "xb.audit.rule",
        "log_model": "xb.audit.log",
        "log_line_model": "xb.audit.log.line",
        "subscribe": False,
        "log_tables": ["xb_audit_log", "xb_audit_log_line"],
    },
}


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
    return exec_m(models, db, uid, "ir.model", "search", [[("model", "=", MODEL)]])[0]


def ensure_top_manager(models, db, uid):
    gids = exec_m(
        models, db, uid, "res.groups", "search",
        [[("name", "=", "Audit Log Manager")]], {"limit": 1},
    )
    if gids:
        exec_m(models, db, uid, "res.users", "write", [[uid], {"groups_id": [(4, gids[0])]}])


def setup_rule(cfg: dict, models, db, uid, model_id: int) -> int:
    rule_model = cfg["rule_model"]
    if rule_model == "top.user.audit.rule":
        ensure_top_manager(models, db, uid)
    existing = exec_m(
        models, db, uid, rule_model, "search", [[("model_id", "=", model_id)]], {"limit": 1},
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
    if rule_model == "xb.audit.rule":
        vals["log_mode"] = "fast"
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


def fast_sql_cleanup_partners(db: str, tag_prefix: str | None = None) -> int:
    """Delete bench partners via SQL (bypasses audit unlink hooks)."""
    pattern = tag_prefix or f"{NAME_PREFIX}/%"
    sql = f"DELETE FROM res_partner WHERE name LIKE '{pattern}%';"
    out = subprocess.run(
        ["docker", "exec", "audit-bench-pg", "psql", "-U", "odoo", "-d", db, "-c", sql],
        capture_output=True,
        text=True,
        check=False,
    )
    if out.returncode != 0:
        return 0
    for line in out.stderr.splitlines() + out.stdout.splitlines():
        if line.startswith("DELETE "):
            try:
                return int(line.split()[1])
            except (IndexError, ValueError):
                pass
    return 0


def cleanup_bench_partners(models, db, uid, tag: str) -> int:
    return fast_sql_cleanup_partners(db, tag)


def truncate_audit_tables(db: str, tables: list[str]) -> None:
    if not tables:
        return
    joined = ", ".join(tables)
    sql = f"TRUNCATE {joined} RESTART IDENTITY CASCADE;"
    subprocess.run(
        ["docker", "exec", "audit-bench-pg", "psql", "-U", "odoo", "-d", db, "-c", sql],
        capture_output=True,
        check=False,
    )


def bulk_create(models, db, uid, n: int, tag: str) -> tuple[float, int]:
    """Create *n* partners in CHUNK_SIZE batches; return (seconds, created_count)."""
    t0 = time.perf_counter()
    created = 0
    base = int(time.time())
    chunk_idx = 0
    while created < n:
        take = min(CHUNK_SIZE, n - created)
        vals_list = [
            {
                "name": f"{NAME_PREFIX}/{tag}/{base}/{created + i}",
                "email": f"bench.{tag}.{created + i}@scale.local",
            }
            for i in range(take)
        ]
        exec_m(models, db, uid, MODEL, "create", [vals_list])
        created += take
        chunk_idx += 1
        if chunk_idx % 50 == 0 or created >= n:
            elapsed = time.perf_counter() - t0
            rate = created / elapsed if elapsed else 0
            print(f"    … {created:,}/{n:,} ({rate:.1f} rec/s)", flush=True)
    return time.perf_counter() - t0, created


def count_logs(models, db, uid, cfg: dict) -> dict:
    return {
        "logs": exec_m(models, db, uid, cfg["log_model"], "search_count", [[]]),
        "lines": exec_m(models, db, uid, cfg["log_line_model"], "search_count", [[]]),
    }


def partner_count(models, db, uid, tag: str) -> int:
    return exec_m(
        models, db, uid, MODEL, "search_count",
        [[("name", "ilike", f"{NAME_PREFIX}/{tag}%")]],
    )


def pg_sizes(db: str) -> dict:
    sql = """
    SELECT relname, pg_total_relation_size(relid) AS bytes
    FROM pg_catalog.pg_statio_user_tables
    WHERE relname IN (
      'res_partner',
      'auditlog_log', 'auditlog_log_line',
      'inom_audit_trail_log', 'inom_audit_trail_log_line',
      'top_user_audit_log', 'top_user_audit_log_line',
      'xb_audit_log', 'xb_audit_log_line'
    )
    OR relname LIKE '%audit%'
    ORDER BY bytes DESC LIMIT 25;
    """
    out = subprocess.run(
        ["docker", "exec", "audit-bench-pg", "psql", "-U", "odoo", "-d", db,
         "-t", "-A", "-F", "|", "-c", sql],
        capture_output=True, text=True, check=False,
    )
    sizes = {}
    for line in out.stdout.strip().splitlines():
        if "|" in line:
            name, b = line.split("|", 1)
            sizes[name.strip()] = int(b.strip())
    return sizes


def benchmark_solution(key: str, cfg: dict, scales: list[int], on_scale_done=None) -> BenchResult:
    db = cfg["db"]
    uid, models = odoo_connect(db)
    mid = partner_model_id(models, db, uid)
    res = BenchResult(solution=key, label=cfg["label"], db=db, partner_model_id=mid)
    try:
        res.rule_id = setup_rule(cfg, models, db, uid, mid)
    except Exception as e:
        res.errors.append(f"setup_rule: {e}")
        return res

    for n in scales:
        tag = f"n{n}"
        print(f"  scale {n:,}: cleanup…", flush=True)
        try:
            removed = fast_sql_cleanup_partners(db, NAME_PREFIX)
            truncate_audit_tables(db, cfg.get("log_tables", []))
            print(f"  scale {n:,}: removed {removed:,} old partners, create {n:,}…", flush=True)
            create_s, created = bulk_create(models, db, uid, n, tag)
            logs = count_logs(models, db, uid, cfg)
            partners = partner_count(models, db, uid, tag)
            res.scenarios[f"scale_{n}"] = {
                "target_count": n,
                "created": created,
                "create_seconds": round(create_s, 2),
                "create_per_sec": round(created / create_s, 2) if create_s else 0,
                "ms_per_record": round(1000 * create_s / created, 3) if created else 0,
                "partners_in_db": partners,
                "logs_after": logs["logs"],
                "lines_after": logs["lines"],
                "log_ratio": round(logs["logs"] / created, 3) if created else 0,
            }
            print(
                f"  scale {n:,}: done {created/create_s:.1f} rec/s, "
                f"logs={logs['logs']:,} lines={logs['lines']:,}",
                flush=True,
            )
            if on_scale_done:
                on_scale_done(res, n)
        except Exception as e:
            res.errors.append(f"scale_{n}: {e}")
            print(f"  scale {n:,}: ERROR {e}", flush=True)

    try:
        res.db_stats = pg_sizes(db)
    except Exception as e:
        res.errors.append(f"pg_sizes: {e}")
    return res


def parse_args():
    p = argparse.ArgumentParser(description="Audit scale benchmark (res.partner)")
    p.add_argument(
        "--scales", default=",".join(str(s) for s in SCALE_SIZES),
        help="Comma-separated record counts (default: 100000,500000,1000000)",
    )
    p.add_argument(
        "--only", default="",
        help="Run one solution key: oca|inom|top|zehn|xb",
    )
    p.add_argument("--chunk", type=int, default=CHUNK_SIZE, help="Create batch size")
    return p.parse_args()


def write_payload(path: Path, payload: dict, *, running: bool = False, detail: str = "") -> None:
    payload = dict(payload)
    payload["generated_at"] = datetime.now(timezone.utc).isoformat()
    if running:
        payload["status"] = "running"
        if detail:
            payload["status_detail"] = detail
    else:
        payload.pop("status", None)
        payload.pop("status_detail", None)
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def main():
    global CHUNK_SIZE
    args = parse_args()
    CHUNK_SIZE = args.chunk
    scales = [int(x.strip()) for x in args.scales.split(",") if x.strip()]
    keys = [args.only] if args.only else list(SOLUTIONS.keys())
    if args.only and args.only not in SOLUTIONS:
        sys.exit(f"Unknown solution: {args.only}")

    out_dir = Path(__file__).resolve().parents[1] / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "benchmark_scale_results.json"

    existing = {}
    if results_path.exists():
        existing = json.loads(results_path.read_text(encoding="utf-8")).get("solutions", {})

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "odoo_version": "17.0",
        "url": URL,
        "model": MODEL,
        "chunk_size": CHUNK_SIZE,
        "scale_sizes": scales,
        "mode": "bulk_create_audit_on",
        "solutions": dict(existing),
    }

    for key in keys:
        cfg = SOLUTIONS[key]
        print(f"=== {key} ({cfg['db']}) scales={scales} chunk={CHUNK_SIZE} ===", flush=True)
        t0 = time.perf_counter()
        try:
            def on_scale(res_obj, n_done):
                payload["solutions"][key] = res_obj.__dict__
                done = len(res_obj.scenarios)
                write_payload(
                    results_path, payload, running=done < len(scales),
                    detail=f"{cfg['label']}: {done}/{len(scales)} mức ({n_done:,} records vừa xong)",
                )

            result = benchmark_solution(key, cfg, scales, on_scale_done=on_scale)
            payload["solutions"][key] = result.__dict__
            write_payload(
                results_path, payload,
                running=key != keys[-1],
                detail=f"{cfg['label']}: hoàn tất {len(scales)} mức",
            )
        except Exception as e:
            payload["solutions"][key] = {"error": str(e), "label": cfg["label"]}
            print(f"FATAL {key}: {e}", flush=True)
        print(f"=== {key} finished in {(time.perf_counter()-t0)/60:.1f} min ===\n", flush=True)

    write_payload(results_path, payload)
    print(f"Wrote {results_path}")


if __name__ == "__main__":
    main()

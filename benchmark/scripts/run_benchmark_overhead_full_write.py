#!/usr/bin/env python3
"""XB FULL write overhead: create N partners then write phone @ 100k/200k/300k."""
from __future__ import annotations

import argparse
import json
import subprocess
import time
import xmlrpc.client
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

URL = "http://127.0.0.1:8069"
USER = "admin"
PASSWORD = "admin"
DB = "audit_xb"
MODEL = "res.partner"
NAME_PREFIX = "BenchFullWrite"
CHUNK_SIZE = 100
RULE_MODEL = "xb.audit.rule"
OUTBOX_PARAM = "xb_audit_trail.use_outbox"
AUDIT_TABLES = ["xb_audit_outbox", "xb_audit_log", "xb_audit_log_line"]
INACTIVE_CTX = {"active_test": False}


@dataclass
class ModeResult:
    mode: str
    scenarios: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)


def odoo_connect(db: str = DB):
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


def setup_rule(models, db, uid, model_id: int, log_mode: str) -> int:
    existing = exec_m(
        models, db, uid, RULE_MODEL, "search",
        [[("model_name", "=", MODEL)]],
        {"limit": 1, "context": INACTIVE_CTX},
    )
    vals = {
        "name": f"Full write bench {MODEL}",
        "model_id": model_id,
        "log_create": True,
        "log_write": True,
        "log_unlink": True,
        "log_read": False,
        "log_mode": log_mode,
        "active": True,
    }
    if existing:
        exec_m(models, db, uid, RULE_MODEL, "write", [existing, vals])
        return existing[0]
    return exec_m(models, db, uid, RULE_MODEL, "create", [vals])


def set_rules_active(models, db, uid, active: bool) -> None:
    rule_ids = exec_m(
        models, db, uid, RULE_MODEL, "search", [[]], {"context": INACTIVE_CTX},
    )
    if rule_ids:
        exec_m(models, db, uid, RULE_MODEL, "write", [rule_ids, {"active": active}])


def set_outbox(models, db, uid, enabled: bool) -> None:
    val = "True" if enabled else "False"
    existing = exec_m(models, db, uid, "ir.config_parameter", "search", [[("key", "=", OUTBOX_PARAM)]])
    if existing:
        exec_m(models, db, uid, "ir.config_parameter", "write", [existing, {"value": val}])
    else:
        exec_m(models, db, uid, "ir.config_parameter", "create", [{"key": OUTBOX_PARAM, "value": val}])


def prepare_lab(models, db, uid) -> None:
    set_outbox(models, db, uid, False)


def fast_sql_cleanup_partners(db: str) -> int:
    sql = f"DELETE FROM res_partner WHERE name LIKE '{NAME_PREFIX}/%';"
    out = subprocess.run(
        ["docker", "exec", "audit-bench-pg", "psql", "-U", "odoo", "-d", db, "-c", sql],
        capture_output=True,
        text=True,
        check=False,
    )
    for line in out.stderr.splitlines() + out.stdout.splitlines():
        if line.startswith("DELETE "):
            try:
                return int(line.split()[1])
            except (IndexError, ValueError):
                pass
    return 0


def truncate_audit_tables(db: str) -> None:
    tables = []
    for table in AUDIT_TABLES:
        check = subprocess.run(
            ["docker", "exec", "audit-bench-pg", "psql", "-U", "odoo", "-d", db, "-t", "-A", "-c",
             f"SELECT to_regclass('public.{table}') IS NOT NULL;"],
            capture_output=True,
            text=True,
            check=False,
        )
        if check.stdout.strip() == "t":
            tables.append(table)
    if tables:
        sql = f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE;"
        subprocess.run(
            ["docker", "exec", "audit-bench-pg", "psql", "-U", "odoo", "-d", db, "-c", sql],
            capture_output=True,
            check=False,
        )


def bulk_create(models, db, uid, n: int, tag: str, chunk_size: int) -> tuple[float, int]:
    t0 = time.perf_counter()
    created = 0
    base = int(time.time())
    chunk_idx = 0
    while created < n:
        take = min(chunk_size, n - created)
        vals_list = [
            {
                "name": f"{NAME_PREFIX}/{tag}/{base}/{created + i}",
                "email": f"fullwrite.{tag}.{created + i}@bench.local",
            }
            for i in range(take)
        ]
        exec_m(models, db, uid, MODEL, "create", [vals_list])
        created += take
        chunk_idx += 1
        if chunk_idx % 50 == 0 or created >= n:
            elapsed = time.perf_counter() - t0
            print(f"    create … {created:,}/{n:,} ({created / elapsed:.1f} rec/s)", flush=True)
    return time.perf_counter() - t0, created


def bulk_write_phone(models, db, uid, tag: str, chunk_size: int) -> tuple[float, int]:
    t0 = time.perf_counter()
    updated = 0
    last_id = 0
    stamp = int(time.time())
    while True:
        ids = exec_m(
            models, db, uid, MODEL, "search",
            [[("name", "ilike", f"{NAME_PREFIX}/{tag}%"), ("id", ">", last_id)]],
            {"limit": chunk_size, "order": "id asc"},
        )
        if not ids:
            break
        exec_m(models, db, uid, MODEL, "write", [ids, {"phone": f"+{stamp}-{updated}"}])
        updated += len(ids)
        last_id = ids[-1]
        if updated % 5000 < chunk_size:
            elapsed = time.perf_counter() - t0
            print(f"    write … {updated:,} ({updated / elapsed:.1f} rec/s)", flush=True)
    return time.perf_counter() - t0, updated


def sql_audit_counts(db: str) -> dict:
    sql = """
    SELECT
      (SELECT count(*)::int FROM xb_audit_log),
      (SELECT count(*)::int FROM xb_audit_log_line);
    """
    out = subprocess.run(
        ["docker", "exec", "audit-bench-pg", "psql", "-U", "odoo", "-d", db,
         "-t", "-A", "-F", "|", "-c", sql],
        capture_output=True,
        text=True,
        check=False,
    )
    line = out.stdout.strip().splitlines()[0] if out.stdout.strip() else "0|0"
    logs, lines = (int(x) for x in line.split("|"))
    return {"logs": logs, "lines": lines}


def pct_overhead(baseline_s: float, measured_s: float) -> float | None:
    if not baseline_s:
        return None
    return round(100 * (measured_s - baseline_s) / baseline_s, 2)


def run_mode(
    mode: str,
    models,
    db: str,
    uid: int,
    scales: list[int],
    rule_id: int,
    chunk_size: int,
) -> ModeResult:
    res = ModeResult(mode=mode)
    if mode == "baseline_off":
        set_rules_active(models, db, uid, False)
    elif mode == "sync_full":
        set_rules_active(models, db, uid, True)
    else:
        raise ValueError(mode)

    for n in scales:
        tag = f"{mode}_n{n}"
        print(f"  [{mode}] scale {n:,}: cleanup…", flush=True)
        try:
            removed = fast_sql_cleanup_partners(db)
            truncate_audit_tables(db)
            print(f"  [{mode}] scale {n:,}: removed {removed:,}", flush=True)
            create_s, created = bulk_create(models, db, uid, n, tag, chunk_size)
            write_s, written = bulk_write_phone(models, db, uid, tag, chunk_size)
            total_s = create_s + write_s
            counts = sql_audit_counts(db)
            res.scenarios[f"scale_{n}"] = {
                "target_count": n,
                "created": created,
                "written": written,
                "create_seconds": round(create_s, 2),
                "write_seconds": round(write_s, 2),
                "total_seconds": round(total_s, 2),
                "create_per_sec": round(created / create_s, 2) if create_s else 0,
                "write_per_sec": round(written / write_s, 2) if write_s else 0,
                "total_per_sec": round(created / total_s, 2) if total_s else 0,
                "logs_after": counts["logs"],
                "lines_after": counts["lines"],
                "write_log_ratio": round(counts["logs"] / written, 3) if written else 0,
                "lines_per_write": round(counts["lines"] / written, 3) if written else 0,
                "rule_id": rule_id,
            }
            print(
                f"  [{mode}] scale {n:,}: create {created/create_s:.0f} rec/s, "
                f"write {written/write_s:.0f} rec/s, logs={counts['logs']:,}, lines={counts['lines']:,}",
                flush=True,
            )
        except Exception as exc:
            res.errors.append(f"scale_{n}: {exc}")
            print(f"  [{mode}] scale {n:,}: ERROR {exc}", flush=True)
    return res


def build_summary(scales: list[int], modes: dict[str, ModeResult]) -> dict:
    baseline = modes.get("baseline_off")
    sync = modes.get("sync_full")
    summary = {}
    for n in scales:
        key = f"scale_{n}"
        b = (baseline.scenarios.get(key) or {}) if baseline else {}
        s = (sync.scenarios.get(key) or {}) if sync else {}
        b_write = b.get("write_seconds") or 0
        s_write = s.get("write_seconds") or 0
        b_total = b.get("total_seconds") or 0
        s_total = s.get("total_seconds") or 0
        summary[key] = {
            "baseline_create_seconds": b.get("create_seconds"),
            "baseline_write_seconds": b_write,
            "baseline_total_seconds": b_total,
            "sync_create_seconds": s.get("create_seconds"),
            "sync_write_seconds": s_write,
            "sync_total_seconds": s_total,
            "create_overhead_pct": pct_overhead(b.get("create_seconds") or 0, s.get("create_seconds") or 0),
            "write_overhead_pct": pct_overhead(b_write, s_write),
            "total_overhead_pct": pct_overhead(b_total, s_total),
            "sync_lines_after": s.get("lines_after"),
            "sync_lines_per_write": s.get("lines_per_write"),
        }
    return summary


def print_summary(summary: dict) -> None:
    print("\n=== FULL write overhead (% vs baseline) ===", flush=True)
    print(
        f"{'Scale':>10} | {'Write%':>7} | {'Total%':>7} | {'Base write(s)':>13} | "
        f"{'Sync write(s)':>13} | {'Lines/write':>11}",
        flush=True,
    )
    print("-" * 78, flush=True)
    for key in sorted(summary, key=lambda k: int(k.split("_")[1])):
        row = summary[key]
        n = key.replace("scale_", "")
        print(
            f"{int(n):>10,} | {row['write_overhead_pct'] or 0:>6.2f}% | "
            f"{row['total_overhead_pct'] or 0:>6.2f}% | {row['baseline_write_seconds']:>13.2f} | "
            f"{row['sync_write_seconds']:>13.2f} | {row['sync_lines_per_write'] or 0:>11.2f}",
            flush=True,
        )


def main():
    p = argparse.ArgumentParser(description="XB FULL write overhead benchmark")
    p.add_argument("--scales", default="100000,200000,300000")
    p.add_argument("--chunk", type=int, default=CHUNK_SIZE)
    p.add_argument("--modes", default="baseline_off,sync_full")
    args = p.parse_args()

    scales = [int(x.strip()) for x in args.scales.split(",") if x.strip()]
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    out_dir = Path(__file__).resolve().parents[1] / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "benchmark_overhead_full_write_results.json"

    uid, models = odoo_connect()
    mid = partner_model_id(models, DB, uid)
    rule_id = setup_rule(models, DB, uid, mid, "full")
    prepare_lab(models, DB, uid)

    payload = {
        "odoo_version": "17.0",
        "url": URL,
        "db": DB,
        "model": MODEL,
        "log_mode": "full",
        "scenario": "bulk_create_then_write_phone",
        "chunk_size": args.chunk,
        "scale_sizes": scales,
        "modes_run": modes,
        "results": {},
    }

    mode_results: dict[str, ModeResult] = {}
    for mode in modes:
        print(f"\n=== {mode} log_mode=full scales={scales} ===", flush=True)
        t0 = time.perf_counter()
        mode_results[mode] = run_mode(mode, models, DB, uid, scales, rule_id, args.chunk)
        payload["results"][mode] = mode_results[mode].__dict__
        payload["overhead"] = build_summary(scales, mode_results)
        payload["generated_at"] = datetime.now(timezone.utc).isoformat()
        results_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        print(f"=== {mode} done in {(time.perf_counter() - t0) / 60:.1f} min ===", flush=True)

    print_summary(payload["overhead"])
    payload["generated_at"] = datetime.now(timezone.utc).isoformat()
    results_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(f"\nWrote {results_path}", flush=True)


if __name__ == "__main__":
    main()

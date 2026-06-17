#!/usr/bin/env python3
"""XB audit overhead vs baseline: rules OFF, sync ON, outbox ON @ 100k/200k/300k."""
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
DB = "audit_xb"
MODEL = "res.partner"
NAME_PREFIX = "BenchOverhead"
CHUNK_SIZE = 100
RULE_MODEL = "xb.audit.rule"
LOG_MODEL = "xb.audit.log"
LINE_MODEL = "xb.audit.log.line"
OUTBOX_MODEL = "xb.audit.outbox"
OUTBOX_PARAM = "xb_audit_trail.use_outbox"
AUDIT_TABLES = ["xb_audit_outbox", "xb_audit_log", "xb_audit_log_line"]
RELAY_BATCH = 500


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


INACTIVE_CTX = {"active_test": False}


def setup_fast_rule(models, db, uid, model_id: int) -> int:
    existing = exec_m(
        models, db, uid, RULE_MODEL, "search",
        [[("model_name", "=", MODEL)]],
        {"limit": 1, "context": INACTIVE_CTX},
    )
    vals = {
        "name": f"Overhead bench {MODEL}",
        "model_id": model_id,
        "log_create": True,
        "log_write": True,
        "log_unlink": True,
        "log_read": False,
        "log_mode": "fast",
        "active": True,
    }
    if existing:
        exec_m(models, db, uid, RULE_MODEL, "write", [existing, vals])
        return existing[0]
    try:
        return exec_m(models, db, uid, RULE_MODEL, "create", [vals])
    except xmlrpc.client.Fault:
        existing = exec_m(
            models, db, uid, RULE_MODEL, "search",
            [[("model_name", "=", MODEL)]],
            {"limit": 1, "context": INACTIVE_CTX},
        )
        if not existing:
            raise
        exec_m(models, db, uid, RULE_MODEL, "write", [existing, vals])
        return existing[0]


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
    if not tables:
        return
    joined = ", ".join(tables)
    sql = f"TRUNCATE {joined} RESTART IDENTITY CASCADE;"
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
                "email": f"overhead.{tag}.{created + i}@bench.local",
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


def sql_audit_counts(db: str) -> dict:
    has_outbox = subprocess.run(
        ["docker", "exec", "audit-bench-pg", "psql", "-U", "odoo", "-d", db, "-t", "-A", "-c",
         "SELECT to_regclass('public.xb_audit_outbox') IS NOT NULL;"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip() == "t"
    outbox_cols = (
        "(SELECT count(*)::int FROM xb_audit_outbox WHERE state = 'pending'),"
        "(SELECT count(*)::int FROM xb_audit_outbox WHERE state = 'done')"
        if has_outbox
        else "0, 0"
    )
    sql = f"""
    SELECT
      (SELECT count(*)::int FROM xb_audit_log),
      (SELECT count(*)::int FROM xb_audit_log_line),
      {outbox_cols};
    """
    out = subprocess.run(
        ["docker", "exec", "audit-bench-pg", "psql", "-U", "odoo", "-d", db,
         "-t", "-A", "-F", "|", "-c", sql],
        capture_output=True,
        text=True,
        check=False,
    )
    line = out.stdout.strip().splitlines()[0] if out.stdout.strip() else "0|0|0|0"
    logs, lines, pending, done = (int(x) for x in line.split("|"))
    return {
        "logs": logs,
        "lines": lines,
        "outbox_pending": pending,
        "outbox_done": done,
    }


def relay_outbox_batch(models, db, uid) -> int:
    return exec_m(models, db, uid, OUTBOX_MODEL, "relay_pending_batch", [RELAY_BATCH])


def drain_outbox(models, db, uid) -> tuple[float, int]:
    t0 = time.perf_counter()
    relayed = 0
    while True:
        before = sql_audit_counts(db)["outbox_pending"]
        if not before:
            break
        relay_outbox_batch(models, db, uid)
        after = sql_audit_counts(db)["outbox_pending"]
        batch = max(before - after, 0)
        relayed += batch or before
        if after >= before:
            raise RuntimeError(f"outbox relay stalled: pending={after}")
        if relayed % 5000 < RELAY_BATCH or after == 0:
            print(f"    … relayed ~{relayed:,}, pending {after:,}", flush=True)
    return time.perf_counter() - t0, relayed


def pct_overhead(baseline_s: float, measured_s: float) -> float | None:
    if not baseline_s:
        return None
    return round(100 * (measured_s - baseline_s) / baseline_s, 2)


def set_outbox_cron_active(models, db, uid, active: bool) -> None:
    cron_ids = exec_m(
        models, db, uid, "ir.cron", "search",
        [[("name", "=", "XB Audit: relay outbox")]],
        {"limit": 1},
    )
    if cron_ids:
        exec_m(models, db, uid, "ir.cron", "write", [cron_ids, {"active": active}])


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
        set_outbox(models, db, uid, False)
        set_rules_active(models, db, uid, False)
    elif mode == "sync_on":
        set_outbox(models, db, uid, False)
        set_rules_active(models, db, uid, True)
    elif mode == "outbox_on":
        set_outbox(models, db, uid, True)
        set_rules_active(models, db, uid, True)
        set_outbox_cron_active(models, db, uid, False)
    else:
        raise ValueError(mode)

    try:
        for n in scales:
            tag = f"{mode}_n{n}"
            print(f"  [{mode}] scale {n:,}: cleanup…", flush=True)
            try:
                removed = fast_sql_cleanup_partners(db)
                truncate_audit_tables(db)
                print(f"  [{mode}] scale {n:,}: removed {removed:,}, create {n:,}…", flush=True)
                create_s, created = bulk_create(models, db, uid, n, tag, chunk_size)
                relay_s = 0.0
                relayed = 0
                if mode == "outbox_on":
                    relay_s, relayed = drain_outbox(models, db, uid)
                counts = sql_audit_counts(db)
                scenario = {
                    "target_count": n,
                    "created": created,
                    "create_seconds": round(create_s, 2),
                    "create_per_sec": round(created / create_s, 2) if create_s else 0,
                    "ms_per_record": round(1000 * create_s / created, 3) if created else 0,
                    "logs_after": counts["logs"],
                    "lines_after": counts["lines"],
                    "outbox_pending": counts["outbox_pending"],
                    "outbox_done": counts["outbox_done"],
                    "log_ratio": round(counts["logs"] / created, 3) if created else 0,
                    "rule_id": rule_id,
                }
                if mode == "outbox_on":
                    scenario["relay_seconds"] = round(relay_s, 2)
                    scenario["relay_count"] = relayed
                    scenario["total_seconds"] = round(create_s + relay_s, 2)
                    scenario["total_per_sec"] = (
                        round(created / (create_s + relay_s), 2) if (create_s + relay_s) else 0
                    )
                res.scenarios[f"scale_{n}"] = scenario
                extra = ""
                if mode == "outbox_on":
                    extra = f", relay {relay_s:.1f}s, total {create_s + relay_s:.1f}s"
                print(
                    f"  [{mode}] scale {n:,}: {created/create_s:.1f} rec/s"
                    f", logs={counts['logs']:,}{extra}",
                    flush=True,
                )
            except Exception as exc:
                res.errors.append(f"scale_{n}: {exc}")
                print(f"  [{mode}] scale {n:,}: ERROR {exc}", flush=True)
    finally:
        if mode == "outbox_on":
            set_outbox_cron_active(models, db, uid, True)
    return res


def build_overhead_summary(scales: list[int], modes: dict[str, ModeResult]) -> dict:
    baseline = modes.get("baseline_off")
    sync = modes.get("sync_on")
    outbox = modes.get("outbox_on")
    summary = {}
    for n in scales:
        key = f"scale_{n}"
        b = (baseline.scenarios.get(key) or {}) if baseline else {}
        s = (sync.scenarios.get(key) or {}) if sync else {}
        o = (outbox.scenarios.get(key) or {}) if outbox else {}
        b_s = b.get("create_seconds") or 0
        s_s = s.get("create_seconds") or 0
        o_create = o.get("create_seconds") or 0
        o_relay = o.get("relay_seconds") or 0
        o_total = o.get("total_seconds") or (o_create + o_relay)
        row = {
            "baseline_seconds": b_s,
            "baseline_per_sec": b.get("create_per_sec"),
            "sync_seconds": s_s,
            "sync_per_sec": s.get("create_per_sec"),
            "sync_overhead_pct": pct_overhead(b_s, s_s),
            "outbox_create_seconds": o_create,
            "outbox_create_per_sec": o.get("create_per_sec"),
            "outbox_create_overhead_pct": pct_overhead(b_s, o_create),
            "outbox_relay_seconds": o_relay,
            "outbox_total_seconds": o_total,
            "outbox_total_per_sec": o.get("total_per_sec"),
            "outbox_total_overhead_pct": pct_overhead(b_s, o_total),
        }
        summary[key] = row
    return summary


def parse_args():
    p = argparse.ArgumentParser(description="XB audit overhead benchmark (baseline vs sync vs outbox)")
    p.add_argument("--scales", default="100000,200000,300000")
    p.add_argument("--chunk", type=int, default=CHUNK_SIZE)
    p.add_argument(
        "--modes",
        default="baseline_off,sync_on,outbox_on",
        help="Comma-separated: baseline_off,sync_on,outbox_on",
    )
    return p.parse_args()


def write_payload(path: Path, payload: dict) -> None:
    payload["generated_at"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def print_summary_table(summary: dict) -> None:
    print("\n=== Overhead summary (% vs baseline, rules OFF) ===", flush=True)
    print(
        f"{'Scale':>10} | {'Base(s)':>8} | {'Sync(s)':>8} | {'Sync%':>7} | "
        f"{'Outbox(s)':>9} | {'Out%biz':>8} | {'Relay(s)':>8} | {'Out%tot':>8}",
        flush=True,
    )
    print("-" * 88, flush=True)
    for key in sorted(summary, key=lambda k: int(k.split("_")[1])):
        row = summary[key]
        n = key.replace("scale_", "")
        print(
            f"{int(n):>10,} | {row['baseline_seconds']:>8.2f} | {row['sync_seconds']:>8.2f} | "
            f"{row['sync_overhead_pct'] or 0:>6.2f}% | {row['outbox_create_seconds']:>9.2f} | "
            f"{row['outbox_create_overhead_pct'] or 0:>7.2f}% | {row['outbox_relay_seconds']:>8.2f} | "
            f"{row['outbox_total_overhead_pct'] or 0:>7.2f}%",
            flush=True,
        )


def main():
    args = parse_args()
    scales = [int(x.strip()) for x in args.scales.split(",") if x.strip()]
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    chunk_size = args.chunk

    out_dir = Path(__file__).resolve().parents[1] / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "benchmark_overhead_results.json"

    existing_payload = {}
    if results_path.exists():
        existing_payload = json.loads(results_path.read_text(encoding="utf-8"))

    uid, models = odoo_connect()
    mid = partner_model_id(models, DB, uid)
    rule_id = setup_fast_rule(models, DB, uid, mid)

    payload = {
        "odoo_version": "17.0",
        "url": URL,
        "db": DB,
        "model": MODEL,
        "chunk_size": chunk_size,
        "scale_sizes": sorted(set(existing_payload.get("scale_sizes", []) + scales)),
        "modes_run": sorted(set(existing_payload.get("modes_run", []) + modes)),
        "note": (
            "baseline_off = xb_audit_trail installed, rule inactive (hook overhead only); "
            "sync_on = FAST create + xb_audit_log in same TX; "
            "outbox_on = enqueue in TX + relay after create"
        ),
        "results": dict(existing_payload.get("results", {})),
    }

    mode_results: dict[str, ModeResult] = {}
    for mode_key, mode_data in payload["results"].items():
        if mode_key not in modes:
            restored = ModeResult(mode=mode_key)
            restored.scenarios = dict(mode_data.get("scenarios", {}))
            restored.errors = list(mode_data.get("errors", []))
            mode_results[mode_key] = restored

    for mode in modes:
        print(f"\n=== mode={mode} scales={scales} ===", flush=True)
        t0 = time.perf_counter()
        run_result = run_mode(mode, models, DB, uid, scales, rule_id, chunk_size)
        prior = mode_results.get(mode)
        if prior:
            merged = ModeResult(mode=mode)
            merged.scenarios = dict(prior.scenarios)
            merged.scenarios.update(run_result.scenarios)
            merged.errors = list(prior.errors) + run_result.errors
            mode_results[mode] = merged
        else:
            mode_results[mode] = run_result
        payload["results"][mode] = mode_results[mode].__dict__
        all_scales = sorted({
            int(k.split("_")[1])
            for mr in mode_results.values()
            for k in mr.scenarios
        })
        payload["scale_sizes"] = all_scales
        payload["overhead"] = build_overhead_summary(all_scales, mode_results)
        write_payload(results_path, payload)
        print(f"=== {mode} done in {(time.perf_counter() - t0) / 60:.1f} min ===", flush=True)

    print_summary_table(payload["overhead"])
    write_payload(results_path, payload)
    print(f"\nWrote {results_path}", flush=True)


if __name__ == "__main__":
    main()

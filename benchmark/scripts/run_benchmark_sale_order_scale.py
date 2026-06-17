#!/usr/bin/env python3
"""Benchmark sale.order @ scale: create, write, confirm — baseline vs audit FAST."""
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
DB = "ai_audit_lab"
PG_CONTAINER = "ai-audit-pg"
USER = "admin"
PASSWORD = "admin"
MODEL = "sale.order"
PREFIX = "BenchSO"
CHUNK = 50
RULE_MODEL = "xb.audit.rule"
OUTBOX_PARAM = "xb_audit_trail.use_outbox"
AUDIT_TABLES = ["xb_audit_outbox", "xb_audit_log", "xb_audit_log_line"]
INACTIVE_CTX = {"active_test": False}


@dataclass
class PhaseResult:
    seconds: float = 0.0
    count: int = 0
    per_sec: float = 0.0
    logs: int = 0
    lines: int = 0


@dataclass
class ModeResult:
    mode: str
    scale: int
    create: PhaseResult = field(default_factory=PhaseResult)
    write: PhaseResult = field(default_factory=PhaseResult)
    confirm: PhaseResult = field(default_factory=PhaseResult)
    order_ids: list = field(default_factory=list)
    errors: list = field(default_factory=list)


def odoo_connect(url: str, db: str):
    common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common", allow_none=True)
    uid = common.authenticate(db, USER, PASSWORD, {})
    if not uid:
        raise RuntimeError(f"Auth failed db={db} url={url}")
    models = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object", allow_none=True)
    return uid, models


def exec_m(models, db, uid, model, method, args=None, kwargs=None):
    return models.execute_kw(db, uid, PASSWORD, model, method, args or [], kwargs or {})


def psql(db: str, sql: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "exec", PG_CONTAINER, "psql", "-U", "odoo", "-d", db, "-c", sql],
        capture_output=True,
        text=True,
        check=False,
    )


def sql_counts(db: str) -> dict:
    out = psql(
        db,
        """
        SELECT
          (SELECT count(*)::int FROM xb_audit_log),
          (SELECT count(*)::int FROM xb_audit_log_line),
          (SELECT count(*)::int FROM sale_order WHERE client_order_ref LIKE 'BenchSO/%');
        """,
    )
    line = out.stdout.strip().split("\n")[-2] if out.stdout else "0|0|0"
    parts = [p.strip() for p in line.split("|")]
    while len(parts) < 3:
        parts.append("0")
    return {"logs": int(parts[0]), "lines": int(parts[1]), "orders": int(parts[2])}


def cleanup_bench(db: str) -> None:
    psql(
        db,
        f"""
        DELETE FROM sale_order_line sol
        USING sale_order so
        WHERE sol.order_id = so.id AND so.client_order_ref LIKE '{PREFIX}/%';
        DELETE FROM sale_order WHERE client_order_ref LIKE '{PREFIX}/%';
        """,
    )
    joined = ", ".join(AUDIT_TABLES)
    psql(db, f"TRUNCATE {joined} RESTART IDENTITY CASCADE;")


def setup_bench(models, db, uid) -> int:
    existing = exec_m(
        models, db, uid, RULE_MODEL, "search",
        [[("model_name", "=", MODEL)]],
        {"limit": 1, "context": INACTIVE_CTX},
    )
    vals = {
        "name": f"Bench {MODEL}",
        "model_id": exec_m(models, db, uid, "ir.model", "search", [[("model", "=", MODEL)]])[0],
        "log_create": True,
        "log_write": True,
        "log_unlink": True,
        "log_read": False,
        "log_mode": "fast",
        "active": True,
    }
    if existing:
        exec_m(models, db, uid, RULE_MODEL, "write", [existing, vals])
        rule_id = existing[0]
    else:
        rule_id = exec_m(models, db, uid, RULE_MODEL, "create", [vals])
    param = exec_m(models, db, uid, "ir.config_parameter", "search", [[("key", "=", OUTBOX_PARAM)]])
    if param:
        exec_m(models, db, uid, "ir.config_parameter", "write", [param, {"value": "False"}])
    return rule_id


def set_rule_active(models, db, uid, active: bool) -> None:
    ids = exec_m(models, db, uid, RULE_MODEL, "search", [[]], {"context": INACTIVE_CTX})
    if ids:
        exec_m(models, db, uid, RULE_MODEL, "write", [ids, {"active": active}])


def ensure_product_partner(models, db, uid) -> tuple[int, int]:
    prod_ids = exec_m(
        models, db, uid, "product.product", "search",
        [[("default_code", "=", "BENCH-SO-PROD")]], {"limit": 1},
    )
    if prod_ids:
        product_id = prod_ids[0]
    else:
        product_id = exec_m(models, db, uid, "product.product", "create", [{
            "name": "Bench SO Product",
            "default_code": "BENCH-SO-PROD",
            "type": "service",
            "list_price": 100.0,
        }])
    partner_ids = exec_m(models, db, uid, "res.partner", "search", [[]], {"limit": 1})
    if not partner_ids:
        partner_ids = [exec_m(models, db, uid, "res.partner", "create", [{
            "name": "Bench SO Customer",
            "email": "bench.so@local",
        }])]
    return partner_ids[0], product_id


def bulk_create_orders(
    models, db, uid, n: int, tag: str, partner_id: int, product_id: int, chunk: int,
) -> tuple[float, list[int]]:
    t0 = time.perf_counter()
    ids: list[int] = []
    base = int(time.time())
    created = 0
    while created < n:
        take = min(chunk, n - created)
        vals_list = [
            {
                "partner_id": partner_id,
                "client_order_ref": f"{PREFIX}/{tag}/{base}/{created + i}",
                "order_line": [(0, 0, {
                    "product_id": product_id,
                    "product_uom_qty": 1,
                    "price_unit": 100.0,
                })],
            }
            for i in range(take)
        ]
        new_ids = exec_m(models, db, uid, MODEL, "create", [vals_list])
        if isinstance(new_ids, int):
            new_ids = [new_ids]
        ids.extend(new_ids)
        created += take
        if created % 1000 == 0 or created >= n:
            elapsed = time.perf_counter() - t0
            print(f"    create {created:,}/{n:,} ({created/elapsed:.1f} SO/s)", flush=True)
    return time.perf_counter() - t0, ids


def bulk_write_orders(models, db, uid, order_ids: list[int], chunk: int) -> tuple[float, int]:
    t0 = time.perf_counter()
    stamp = int(time.time())
    written = 0
    for i in range(0, len(order_ids), chunk):
        batch = order_ids[i:i + chunk]
        exec_m(models, db, uid, MODEL, "write", [batch, {"note": f"Bench write {stamp}"}])
        written += len(batch)
        if written % 1000 == 0 or written >= len(order_ids):
            elapsed = time.perf_counter() - t0
            print(f"    write {written:,}/{len(order_ids):,} ({written/elapsed:.1f} SO/s)", flush=True)
    return time.perf_counter() - t0, written


def bulk_confirm_orders(models, db, uid, order_ids: list[int], report_every: int = 500) -> tuple[float, int]:
    t0 = time.perf_counter()
    confirmed = 0
    for oid in order_ids:
        exec_m(models, db, uid, MODEL, "action_confirm", [[oid]])
        confirmed += 1
        if confirmed % report_every == 0 or confirmed >= len(order_ids):
            elapsed = time.perf_counter() - t0
            print(f"    confirm {confirmed:,}/{len(order_ids):,} ({confirmed/elapsed:.1f} SO/s)", flush=True)
    return time.perf_counter() - t0, confirmed


def pct_overhead(base: float, measured: float) -> float | None:
    if not base:
        return None
    return round(100 * (measured - base) / base, 2)


def run_mode(
    mode: str,
    scale: int,
    models,
    db: str,
    uid: int,
    partner_id: int,
    product_id: int,
    chunk: int,
    skip_confirm: bool,
) -> ModeResult:
    res = ModeResult(mode=mode, scale=scale)
    tag = f"{mode}_n{scale}"
    set_rule_active(models, db, uid, mode == "audit_on")
    print(f"\n=== [{mode}] scale={scale:,} ===", flush=True)
    try:
        print("  cleanup…", flush=True)
        cleanup_bench(db)
        counts0 = sql_counts(db)
        print(f"  create {scale:,}…", flush=True)
        create_s, order_ids = bulk_create_orders(
            models, db, uid, scale, tag, partner_id, product_id, chunk,
        )
        c1 = sql_counts(db)
        res.create = PhaseResult(
            seconds=round(create_s, 2),
            count=scale,
            per_sec=round(scale / create_s, 2) if create_s else 0,
            logs=c1["logs"],
            lines=c1["lines"],
        )
        logs_before_write = c1["logs"]
        print(f"  write {scale:,}…", flush=True)
        write_s, written = bulk_write_orders(models, db, uid, order_ids, chunk)
        c2 = sql_counts(db)
        res.write = PhaseResult(
            seconds=round(write_s, 2),
            count=written,
            per_sec=round(written / write_s, 2) if write_s else 0,
            logs=c2["logs"] - logs_before_write,
            lines=c2["lines"] - c1["lines"],
        )
        if skip_confirm:
            res.order_ids = []
            print("  confirm skipped", flush=True)
        else:
            print(f"  confirm {scale:,}…", flush=True)
            confirm_s, confirmed = bulk_confirm_orders(models, db, uid, order_ids)
            c3 = sql_counts(db)
            res.confirm = PhaseResult(
                seconds=round(confirm_s, 2),
                count=confirmed,
                per_sec=round(confirmed / confirm_s, 2) if confirm_s else 0,
                logs=c3["logs"] - c2["logs"],
                lines=c3["lines"] - c2["lines"],
            )
        res.order_ids = []
        print(
            f"  done create={res.create.per_sec} write={res.write.per_sec} SO/s"
            + (f" confirm={res.confirm.per_sec} SO/s" if not skip_confirm else ""),
            flush=True,
        )
    except Exception as exc:
        res.errors.append(str(exc))
        print(f"  ERROR {exc}", flush=True)
    return res


def build_summary(baseline: ModeResult, audit: ModeResult) -> dict:
    return {
        "create_overhead_pct": pct_overhead(baseline.create.seconds, audit.create.seconds),
        "write_overhead_pct": pct_overhead(baseline.write.seconds, audit.write.seconds),
        "confirm_overhead_pct": pct_overhead(baseline.confirm.seconds, audit.confirm.seconds),
        "total_baseline_s": round(
            baseline.create.seconds + baseline.write.seconds + baseline.confirm.seconds, 2
        ),
        "total_audit_s": round(
            audit.create.seconds + audit.write.seconds + audit.confirm.seconds, 2
        ),
        "total_overhead_pct": pct_overhead(
            baseline.create.seconds + baseline.write.seconds + baseline.confirm.seconds,
            audit.create.seconds + audit.write.seconds + audit.confirm.seconds,
        ),
    }


def parse_args():
    p = argparse.ArgumentParser(description="sale.order benchmark create/write/confirm")
    p.add_argument("--url", default=URL)
    p.add_argument("--db", default=DB)
    p.add_argument("--pg-container", default=PG_CONTAINER)
    p.add_argument("--scale", type=int, default=100_000)
    p.add_argument("--chunk", type=int, default=CHUNK)
    p.add_argument("--modes", default="baseline_off,audit_on")
    p.add_argument("--skip-confirm", action="store_true")
    return p.parse_args()


def main():
    global URL, DB, PG_CONTAINER, CHUNK
    args = parse_args()
    URL, DB, PG_CONTAINER, CHUNK = args.url, args.db, args.pg_container, args.chunk
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    scale = args.scale

    uid, models = odoo_connect(URL, DB)
    setup_bench(models, DB, uid)
    partner_id, product_id = ensure_product_partner(models, DB, uid)

    out_dir = Path(__file__).resolve().parents[1] / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"benchmark_sale_order_{scale}.json"

    results: dict[str, ModeResult] = {}
    for mode in modes:
        t0 = time.perf_counter()
        results[mode] = run_mode(
            mode, scale, models, DB, uid, partner_id, product_id, CHUNK, args.skip_confirm,
        )
        print(f"=== {mode} finished in {(time.perf_counter()-t0)/60:.1f} min ===", flush=True)

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "url": URL,
        "db": DB,
        "model": MODEL,
        "log_mode": "fast",
        "scale": scale,
        "chunk": CHUNK,
        "phases": ["create", "write"] + ([] if args.skip_confirm else ["confirm"]),
        "results": {k: v.__dict__ for k, v in results.items()},
    }
    if "baseline_off" in results and "audit_on" in results:
        payload["overhead"] = build_summary(results["baseline_off"], results["audit_on"])

    out_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(f"\nWrote {out_path}", flush=True)
    if payload.get("overhead"):
        o = payload["overhead"]
        print(
            f"Overhead: create {o['create_overhead_pct']}% | "
            f"write {o['write_overhead_pct']}% | "
            f"confirm {o.get('confirm_overhead_pct')}% | "
            f"total {o['total_overhead_pct']}%",
            flush=True,
    )


if __name__ == "__main__":
    main()

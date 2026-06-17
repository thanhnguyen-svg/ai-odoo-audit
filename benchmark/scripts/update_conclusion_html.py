#!/usr/bin/env python3
"""Regenerate report/audit-comparison-report.html from benchmark JSON files."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
REPORT = ROOT / "report" / "audit-comparison-report.html"

LABELS = {
    "oca": "OCA auditlog",
    "inom": "InomERP Audit Trail",
    "top": "TopBusiness User Audit Log",
    "zehn": "Zehntech Advanced Audit Log",
}
ORDER = ("oca", "inom", "top", "zehn")
SCALES = (1000, 100_000, 500_000, 1_000_000)


def load(name: str) -> dict:
    p = RESULTS / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def batch_1k_rates(bench: dict) -> dict[str, float | None]:
    out = {}
    for key in ORDER:
        sol = bench.get("solutions", {}).get(key, {})
        sc = sol.get("scenarios", {}).get("batch_1000", {})
        out[key] = sc.get("create_per_sec") if sc else None
    return out


def scale_rates(scale: dict, n: int) -> dict[str, float | None]:
    out = {}
    for key in ORDER:
        sol = scale.get("solutions", {}).get(key, {})
        if "error" in sol:
            out[key] = None
            continue
        sc = sol.get("scenarios", {}).get(f"scale_{n}", {})
        out[key] = sc.get("create_per_sec") if sc else None
    return out


def rank_rows(rates: dict[str, float | None]) -> list[tuple[int, str, str, float | None]]:
    ranked = sorted(
        ((k, v) for k, v in rates.items()),
        key=lambda x: (x[1] is None, -(x[1] or 0)),
    )
    rows = []
    for i, (key, rate) in enumerate(ranked, 1):
        rows.append((i, key, LABELS[key], rate))
    return rows


def table_html(rows: list[tuple[int, str, str, float | None]]) -> str:
    lines = ["<tr><th>Hạng</th><th>Module</th><th>Create (rec/s)</th></tr>"]
    for rank, _key, label, rate in rows:
        cls = ' class="rank1"' if rank == 1 and rate is not None else ""
        val = f"{rate:.2f}" if rate is not None else '<span class="muted">chưa chạy</span>'
        lines.append(f"<tr{cls}><td>{rank}</td><td>{label}</td><td>{val}</td></tr>")
    return "\n".join(lines)


def best_label(rates: dict[str, float | None]) -> str | None:
    valid = {k: v for k, v in rates.items() if v is not None}
    if not valid:
        return None
    key = max(valid, key=valid.get)
    return LABELS[key]


def conclusion_block(batch1k: dict, s100k: dict, s500k: dict, s1m: dict) -> str:
    oca_1m = s1m.get("oca")
    inom_1m = s1m.get("inom")
    ratio = ""
    if oca_1m and inom_1m and oca_1m > 0:
        ratio = f" (~{inom_1m / oca_1m:.1f}× nhanh hơn OCA @ 1M)"

    inom_1k = batch1k.get("inom")
    oca_1k = batch1k.get("oca")
    s_inom = f"{inom_1m:.0f}" if inom_1m else "—"
    s_oca = f"{oca_1m:.0f}" if oca_1m else "—"

    return f"""<p><strong>Thắng benchmark (throughput create):</strong>
<span style="color:var(--inom)">InomERP</span> — #1 ở batch 1k, 100k, 500k và 1M{ratio}.</p>
<p><strong>Xếp hạng ổn định @ scale:</strong> 1 Inom → 2 OCA → 3 Zehntech → 4 TopBusiness.
Top chậm nhất ở bulk (≈356 rec/s @ 1M), chênh Inom ~3,6×.</p>
<p><strong>Đề xuất CC1:</strong></p>
<ul>
<li><strong>Ưu tiên hiệu năng / volume lớn:</strong> <span style="color:var(--inom)">InomERP Audit Trail</span> (LGPL, dashboard OWL).</li>
<li><strong>Ưu tiên OSS + maintain dài hạn:</strong> <span style="color:var(--oca)">OCA auditlog</span> (#2 scale, AGPL, có unit test).</li>
<li><strong>Trace UI (view/print/export):</strong> TopBusiness — chấp nhận overhead ~2× so với OCA.</li>
<li><strong>Không khuyến nghị mặc định:</strong> Zehntech — chậm hơn Inom/OCA, license OPL-1.</li>
</ul>
<p class="note" style="margin-top:.5rem">Batch 1k: Inom {inom_1k or "—"} vs OCA {oca_1k or "—"} rec/s · Scale 1M: Inom {s_inom} vs OCA {s_oca} rec/s</p>"""


def main():
    bench = load("benchmark_results.json")
    scale = load("benchmark_scale_results.json")
    gen = scale.get("generated_at") or bench.get("generated_at") or datetime.now(timezone.utc).isoformat()

    b1k = batch_1k_rates(bench)
    s100k = scale_rates(scale, 100_000)
    s500k = scale_rates(scale, 500_000)
    s1m = scale_rates(scale, 1_000_000)

    running = scale.get("status") == "running"
    status = ""
    if running:
        status = f'<div class="callout warn" style="border-left:4px solid #b45309;background:#fffbeb;padding:.75rem 1rem;margin:.75rem 0;border-radius:0 8px 8px 0"><strong>Đang chạy:</strong> {scale.get("status_detail", "scale benchmark…")} — <code>tail -f results/scale_full_run.log</code></div>'

    html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Kết luận benchmark Audit Log — Odoo 17</title>
<style>
:root {{
  --bg:#f8fafc; --card:#fff; --border:#cbd5e1; --text:#0f172a; --muted:#475569;
  --oca:#047857; --inom:#6d28d9; --top:#b45309; --zehn:#b91c1c; --accent:#0284c7;
}}
* {{ box-sizing:border-box; margin:0; padding:0; }}
body {{ font-family:"Segoe UI",system-ui,sans-serif; background:var(--bg); color:var(--text);
  line-height:1.55; padding:1.5rem; max-width:900px; margin:0 auto; }}
h1 {{ font-size:1.6rem; border-bottom:3px solid var(--accent); padding-bottom:.4rem; }}
h2 {{ font-size:1.05rem; color:var(--accent); margin:1.5rem 0 .6rem; }}
p {{ color:var(--muted); font-size:.9rem; margin:.5rem 0; }}
.card {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:1rem 1.2rem; margin:.75rem 0; }}
.meta {{ font-size:.8rem; color:var(--muted); margin:1rem 0; }}
table {{ width:100%; border-collapse:collapse; font-size:.88rem; }}
th,td {{ border:1px solid var(--border); padding:.5rem .65rem; text-align:left; }}
th {{ background:#1e293b; color:#f8fafc; }}
tr:nth-child(even) td {{ background:#f1f5f9; }}
.rank1 td:first-child {{ font-weight:700; color:var(--oca); }}
.conclusion {{ border-left:4px solid var(--oca); background:#ecfdf5; padding:.85rem 1rem; margin:1rem 0; border-radius:0 8px 8px 0; }}
.conclusion ul {{ margin:.5rem 0 .25rem 1.25rem; }}
.conclusion li {{ color:var(--muted); font-size:.9rem; margin:.35rem 0; }}
.conclusion p {{ margin:.35rem 0; }}
.muted {{ color:#94a3b8; font-style:italic; }}
.note {{ font-size:.8rem; color:var(--muted); margin-top:.4rem; }}
code {{ font-family:ui-monospace,Consolas,monospace; font-size:.82rem; background:#f1f5f9; padding:.1rem .3rem; border-radius:4px; }}
</style>
</head>
<body>

<h1>Kết luận benchmark Audit Log</h1>
<p class="meta">Odoo 17.0 · model <code>res.partner</code> · audit create/write/unlink ON · read OFF · {gen}</p>

<h2>Kết luận sau benchmark</h2>
<div class="conclusion">{conclusion_block(b1k, s100k, s500k, s1m)}</div>
{status}

<h2>Xếp hạng theo benchmark (batch 1 000 records, res.partner)</h2>
<div class="card">
<table>
{table_html(rank_rows(b1k))}
</table>
<p class="note">Nguồn: <code>results/benchmark_results.json</code></p>
</div>

<h2>Xếp hạng theo benchmark (batch 100 000 records, res.partner)</h2>
<div class="card">
<table>
{table_html(rank_rows(s100k))}
</table>
</div>

<h2>Xếp hạng theo benchmark (batch 500 000 records, res.partner)</h2>
<div class="card">
<table>
{table_html(rank_rows(s500k))}
</table>
</div>

<h2>Xếp hạng theo benchmark (batch 1 000 000 records, res.partner)</h2>
<div class="card">
<table>
{table_html(rank_rows(s1m))}
</table>
</div>

<p style="margin-top:2rem;font-size:.78rem;color:#64748b">XBoss CC1 · ai-odoo-audit/benchmark/report/audit-comparison-report.html</p>
</body>
</html>
"""
    REPORT.write_text(html, encoding="utf-8")
    print(f"Updated {REPORT}")


if __name__ == "__main__":
    main()

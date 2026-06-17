#!/usr/bin/env python3
"""Generate detailed HTML comparison report from benchmark + static analysis."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
REPORT = ROOT / "report" / "audit-comparison-report.html"

WEIGHTS = {
    "performance": 0.25,
    "audit_coverage": 0.20,
    "maintainability": 0.15,
    "admin_ux": 0.15,
    "extensibility": 0.10,
    "compliance": 0.10,
    "license": 0.05,
}


def load_json(name: str) -> dict:
    p = RESULTS / name
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def load_bench() -> dict:
    scale = load_json("benchmark_scale_results.json")
    if scale.get("solutions"):
        scale["_scale_mode"] = True
        return scale
    return load_json("benchmark_results.json")


def best_scale_scenario(data: dict, scale_sizes: list[int] | None = None) -> dict:
    sizes = scale_sizes or [1_000_000, 500_000, 100_000]
    for n in sizes:
        sc = data.get("scenarios", {}).get(f"scale_{n}")
        if sc:
            return sc
    return (
        data.get("scenarios", {}).get("batch_1000")
        or data.get("scenarios", {}).get("batch_100", {})
    )


def score_performance(bench: dict) -> dict[str, float]:
    scores = {}
    batch100 = {}
    scale_sizes = bench.get("scale_sizes") or [1_000_000, 500_000, 100_000]
    for key, data in bench.get("solutions", {}).items():
        if "error" in data:
            scores[key] = 0
            continue
        sc = best_scale_scenario(data, scale_sizes)
        if sc:
            rate = sc.get("create_per_sec", 0)
            if not rate and sc.get("create_seconds"):
                n = sc.get("created") or sc.get("create_count") or 1
                rate = n / max(sc.get("create_seconds", 1), 0.01)
            batch100[key] = rate
    if not batch100:
        return {k: 50 for k in bench.get("solutions", {})}
    mx = max(batch100.values()) or 1
    for key in ("oca", "inom", "top", "zehn"):
        if key in batch100:
            scores[key] = round(100 * batch100[key] / mx, 1)
        elif key in bench.get("solutions", {}):
            scores[key] = 0
    return scores


def score_maintainability(analysis: dict) -> dict[str, float]:
    scores = {}
    for key, m in analysis.items():
        s = 50.0
        if m.get("has_tests"):
            s += 25
        if m.get("license") == "AGPL-3":
            s += 10
        elif m.get("license") == "LGPL-3":
            s += 8
        elif m.get("license") == "OPL-1":
            s -= 15
        s -= min(m.get("broad_except_files", 0) * 3, 15)
        if m.get("py_lines", 0) < 2500:
            s += 5
        scores[key] = max(0, min(100, round(s, 1)))
    return scores


def score_audit_coverage(analysis: dict) -> dict[str, float]:
    scores = {}
    feat_weights = {
        "crud_hook_base": 15,
        "field_level_lines": 20,
        "http_session": 10,
        "http_request": 10,
        "view_tracking_js": 15,
        "print_tracking": 10,
        "export_import": 10,
        "archive_tracking": 5,
        "email_notification": 5,
        "dashboard_owl": 5,
        "autovacuum_cron": 5,
        "ip_capture": 5,
        "rbac_groups": 5,
    }
    for key, m in analysis.items():
        f = m.get("features", {})
        total = sum(w for k, w in feat_weights.items() if f.get(k))
        scores[key] = min(100, round(total, 1))
    return scores


def score_admin_ux(analysis: dict) -> dict[str, float]:
    manual = {"oca": 72, "inom": 88, "top": 85, "zehn": 70}
    for key, m in analysis.items():
        if m.get("features", {}).get("dashboard_owl"):
            manual[key] = manual.get(key, 70) + 8
        if m.get("js_files", 0) > 0:
            manual[key] = manual.get(key, 70) + 5
    return manual


def score_extensibility(analysis: dict) -> dict[str, float]:
    scores = {}
    for key, m in analysis.items():
        s = 60
        if m.get("features", {}).get("crud_hook_base"):
            s += 15
        if m.get("py_lines", 0) < 3000:
            s += 10
        if m.get("has_tests"):
            s += 15
        scores[key] = min(100, s)
    return scores


def score_compliance(analysis: dict) -> dict[str, float]:
    scores = {}
    for key, m in analysis.items():
        f = m.get("features", {})
        s = 40
        if f.get("autovacuum_cron"):
            s += 20
        if f.get("rbac_groups"):
            s += 20
        if f.get("field_level_lines"):
            s += 15
        if f.get("ip_capture"):
            s += 5
        scores[key] = min(100, s)
    return scores


def score_license(analysis: dict) -> dict[str, float]:
    lic = {"AGPL-3": 90, "LGPL-3": 85, "OPL-1": 40}
    return {k: lic.get(m.get("license", ""), 50) for k, m in analysis.items()}


def composite(dim_scores: dict[str, dict[str, float]]) -> dict[str, float]:
    keys = []
    seen = set()
    for scores in dim_scores.values():
        for key in scores:
            if key not in seen:
                seen.add(key)
                keys.append(key)
    if not keys:
        keys = list(("oca", "inom", "top", "zehn"))
    out = {}
    for key in keys:
        total = sum(dim_scores[dim].get(key, 0) * w for dim, w in WEIGHTS.items())
        out[key] = round(total, 1)
    return out


def bar(width_pct: float, color: str = "#0284c7") -> str:
    return f'<div class="bar"><div class="fill" style="width:{width_pct}%;background:{color}"></div></div>'


def fmt_bytes(n: int) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def build_html(bench: dict, analysis: dict) -> str:
    labels = {k: analysis.get(k, {}).get("label", k) for k in analysis}
    perf = score_performance(bench)
    maint = score_maintainability(analysis)
    audit = score_audit_coverage(analysis)
    ux = score_admin_ux(analysis)
    ext = score_extensibility(analysis)
    comp = score_compliance(analysis)
    lic = score_license(analysis)
    dims = {
        "performance": perf,
        "audit_coverage": audit,
        "maintainability": maint,
        "admin_ux": ux,
        "extensibility": ext,
        "compliance": comp,
        "license": lic,
    }
    total = composite(dims)
    winner = max(total, key=total.get) if total else "oca"
    colors = {"oca": "#047857", "inom": "#6d28d9", "top": "#b45309", "zehn": "#b91c1c"}

    def rows_scores(dim: str, scores: dict[str, float]) -> str:
        mx = max(scores.values()) if scores else 1
        html = ""
        for key in ("oca", "inom", "top", "zehn"):
            v = scores.get(key, 0)
            html += f"<tr><td>{labels.get(key, key)}</td><td>{v}</td><td>{bar(100 * v / mx, colors.get(key, '#0284c7'))}</td></tr>"
        return html

    scale_mode = bench.get("_scale_mode") or bench.get("mode") == "bulk_create_audit_on"
    scale_sizes = bench.get("scale_sizes") or [100_000, 500_000, 1_000_000]

    bench_rows = ""
    for key in ("oca", "inom", "top", "zehn"):
        sol = bench.get("solutions", {}).get(key, {})
        if "error" in sol:
            cols = 8 if scale_mode else 7
            bench_rows += f"<tr><td>{labels.get(key)}</td><td colspan='{cols}' class='err'>{sol['error']}</td></tr>"
            continue
        if scale_mode:
            for n in scale_sizes:
                sc = sol.get("scenarios", {}).get(f"scale_{n}", {})
                if not sc:
                    continue
                bench_rows += (
                    f"<tr><td>{labels.get(key)}</td><td>{n:,}</td>"
                    f"<td>{sc.get('create_seconds')}</td><td>{sc.get('create_per_sec')}</td>"
                    f"<td>{sc.get('ms_per_record')}</td>"
                    f"<td>{sc.get('logs_after', 0):,}</td><td>{sc.get('lines_after', 0):,}</td>"
                    f"<td>{sc.get('log_ratio')}</td></tr>"
                )
        else:
            for bn in (10, 100, 1000):
                sc = sol.get("scenarios", {}).get(f"batch_{bn}", {})
                if not sc:
                    continue
                bench_rows += (
                    f"<tr><td>{labels.get(key)}</td><td>{bn}</td>"
                    f"<td>{sc.get('create_seconds')}</td><td>{sc.get('create_per_sec')}</td>"
                    f"<td>{sc.get('write_seconds')}</td><td>{sc.get('unlink_seconds')}</td>"
                    f"<td>{sc.get('logs_after')} / {sc.get('lines_after')}</td></tr>"
                )

    method_text = (
        "Scale benchmark: bulk <code>create</code> trên <code>res.partner</code> với audit rule BẬT "
        f"(chunk {bench.get('chunk_size', 100)} records/RPC). Mỗi mức "
        f"{', '.join(f'{n:,}' for n in scale_sizes)}: xóa partner cũ + truncate bảng log → tạo mới → đo throughput."
        if scale_mode else
        "Một instance Odoo 17, bốn database — rule <code>res.partner</code> create/write/unlink, không read."
    )
    bench_table_head = (
        "<tr><th>Module</th><th>Records</th><th>Create (s)</th><th>rec/s</th><th>ms/record</th>"
        "<th>Logs</th><th>Lines</th><th>Log/record</th></tr>"
        if scale_mode else
        "<tr><th>Module</th><th>Batch</th><th>Create (s)</th><th>Create/s</th><th>Write (s)</th>"
        "<th>Unlink (s)</th><th>Logs / Lines</th></tr>"
    )
    perf_scale = None
    if scale_mode:
        for n in sorted(scale_sizes, reverse=True):
            if any(
                bench.get("solutions", {}).get(k, {}).get("scenarios", {}).get(f"scale_{n}")
                for k in ("oca", "inom", "top", "zehn")
            ):
                perf_scale = n
                break
    perf_label = (
        f"Performance (scale {perf_scale:,} create)" if perf_scale else "Performance (scale)"
        if scale_mode else "Performance (batch 100)"
    )
    status_note = ""
    if bench.get("status") == "running":
        status_note = (
            f'<div class="callout warn"><strong>Đang chạy:</strong> '
            f'{bench.get("status_detail", "Scale benchmark chưa hoàn tất — bảng dưới là kết quả tạm.")}</div>'
        )

    feat_rows = ""
    feature_list = [
        ("crud_hook_base", "Hook global trên model base (CRUD)"),
        ("field_level_lines", "Dòng log field-level (old → new)"),
        ("read_logging", "Hỗ trợ log Read/View"),
        ("http_session", "HTTP session tracking"),
        ("http_request", "HTTP request tracking"),
        ("view_tracking_js", "Track mở form (JS)"),
        ("print_tracking", "Track in báo cáo"),
        ("export_import", "Track export/import"),
        ("archive_tracking", "Track archive/unarchive"),
        ("dashboard_owl", "Dashboard OWL"),
        ("email_notification", "Email notification"),
        ("autovacuum_cron", "Cron dọn log cũ"),
        ("ip_capture", "Ghi IP user"),
        ("rbac_groups", "Phân quyền RBAC"),
    ]
    for fk, ft in feature_list:
        feat_rows += f"<tr><td>{ft}</td>"
        for key in ("oca", "inom", "top", "zehn"):
            yes = analysis.get(key, {}).get("features", {}).get(fk, False)
            feat_rows += f"<td class='{'ok' if yes else 'no'}'>{'✓' if yes else '—'}</td>"
        feat_rows += "</tr>"

    code_rows = ""
    for key in ("oca", "inom", "top", "zehn"):
        m = analysis.get(key, {})
        code_rows += (
            f"<tr><td>{labels.get(key)}</td><td>{m.get('version')}</td><td>{m.get('license')}</td>"
            f"<td>{m.get('py_files')}</td><td>{m.get('py_lines')}</td><td>{m.get('xml_files')}</td>"
            f"<td>{m.get('js_files')}</td><td>{'✓' if m.get('has_tests') else '—'}</td>"
            f"<td>{m.get('depends_raw', '')[:60]}</td></tr>"
        )

    db_rows = ""
    for key in ("oca", "inom", "top", "zehn"):
        sol = bench.get("solutions", {}).get(key, {})
        stats = sol.get("db_stats", {})
        if not stats:
            continue
        top_tbl = max(stats.values()) if stats else 1
        parts = ", ".join(f"{k} {fmt_bytes(v)}" for k, v in sorted(stats.items(), key=lambda x: -x[1])[:4])
        db_rows += f"<tr><td>{labels.get(key)}</td><td>{parts}</td></tr>"

    porting_note = (
        "<p><strong>TopBusiness</strong> đã port từ 19.0 → 17.0: "
        "<code>security.xml</code> (bỏ res.groups.privilege), <code>tree</code> view, "
        "<code>type='json'</code> routes, <code>pre_init_hook</code> env/cr, JS <code>useService('rpc')</code>.</p>"
    )
    rec_blocks = ""
    for key in sorted(total, key=total.get, reverse=True):
        rec_blocks += f"<li><strong>{labels.get(key)}</strong> — tổng {total[key]}/100</li>"

    gen = bench.get("generated_at", datetime.now().isoformat())
    project_root = str(ROOT.parent)

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>So sánh Audit Log Odoo 17 — 4 giải pháp</title>
<style>
:root {{
  --bg:#f8fafc; --card:#fff; --border:#cbd5e1; --text:#0f172a; --muted:#475569;
  --oca:#047857; --inom:#6d28d9; --top:#b45309; --zehn:#b91c1c; --accent:#0284c7;
}}
* {{ box-sizing:border-box; margin:0; padding:0; }}
body {{ font-family:"Segoe UI",system-ui,sans-serif; background:var(--bg); color:var(--text);
  line-height:1.55; padding:1.5rem; max-width:1200px; margin:0 auto; }}
h1 {{ font-size:1.8rem; border-bottom:3px solid var(--accent); padding-bottom:.4rem; }}
h2 {{ font-size:1.2rem; color:var(--accent); margin:1.75rem 0 .75rem; border-bottom:1px solid var(--border); padding-bottom:.3rem; }}
h3 {{ font-size:1rem; margin:1rem 0 .5rem; color:var(--inom); }}
p,li {{ color:var(--muted); font-size:.92rem; }}
.card {{ background:var(--card); border:1px solid var(--border); border-radius:10px; padding:1rem 1.2rem; margin:.75rem 0; }}
.meta {{ display:flex; flex-wrap:wrap; gap:.5rem; margin:1rem 0; }}
.pill {{ font-size:.75rem; padding:.2rem .55rem; border-radius:999px; border:1px solid var(--border); background:#fff; }}
.pill.win {{ background:#ecfdf5; border-color:#6ee7b7; color:var(--oca); font-weight:600; }}
table {{ width:100%; border-collapse:collapse; font-size:.85rem; margin:.5rem 0; }}
th,td {{ border:1px solid var(--border); padding:.45rem .6rem; text-align:left; vertical-align:top; }}
th {{ background:#1e293b; color:#f8fafc; }}
tr:nth-child(even) td {{ background:#f1f5f9; }}
.ok {{ color:var(--oca); font-weight:700; text-align:center; }}
.no {{ color:#94a3b8; text-align:center; }}
.err {{ color:var(--zehn); }}
.bar {{ background:#e2e8f0; border-radius:4px; height:14px; overflow:hidden; min-width:120px; }}
.fill {{ height:100%; border-radius:4px; }}
.callout {{ border-left:4px solid var(--accent); background:#e0f2fe; padding:.75rem 1rem; margin:.75rem 0; border-radius:0 8px 8px 0; }}
.callout.warn {{ border-color:var(--top); background:#fffbeb; }}
code,pre {{ font-family:ui-monospace,Consolas,monospace; font-size:.8rem; background:#f1f5f9; padding:.1rem .35rem; border-radius:4px; }}
pre {{ padding:.8rem; overflow-x:auto; white-space:pre-wrap; }}
ul {{ margin:.5rem 0 .5rem 1.25rem; }}
</style>
</head>
<body>
<h1>So sánh Audit Log — Odoo 17.0</h1>
<p class="meta">
  <span class="pill">Benchmark: {gen}</span>
  <span class="pill">Docker <code>odoo:17.0</code> + Postgres 16</span>
  <span class="pill">Model test: <code>res.partner</code></span>
  <span class="pill win">Đề xuất tổng thể: {labels.get(winner, winner)} ({total.get(winner, 0)}/100)</span>
</p>

<div class="callout">
<strong>Phương pháp:</strong> {method_text}
</div>
{status_note}

<h2>1. Tóm tắt điều hành</h2>
<div class="card">
<ul>
{rec_blocks}
</ul>
<p style="margin-top:.75rem"><strong>Kết luận ngắn:</strong>
<ul>
<li><strong>OCA auditlog</strong> — chuẩn cộng đồng AGPL, có unit test, HTTP session/request, autovacuum; phù hợp maintain dài hạn.</li>
<li><strong>InomERP</strong> — dashboard OWL, field picker, cảnh báo read logging; UI quản trị nổi bật.</li>
<li><strong>TopBusiness</strong> — phạm vi sự kiện rộng (view/print/export/import/archive) qua JS; LGPL.</li>
<li><strong>Zehntech</strong> — gần OCA + email alert; license <strong>OPL-1</strong> (rủi ro vendor lock-in).</li>
</ul>
</p>
</div>

<h2>2. Môi trường lab</h2>
<div class="card">
<pre>Path: {project_root}/
Compose: cd benchmark && docker compose up  →  Odoo :8069, Postgres :5448
DB: audit_oca | audit_inom | audit_top | audit_zehn | audit_xb
Modules:
  OCA      → Source/oca/server-tools/auditlog
  Inom     → Source/oca/inom_audit_trail
  Top      → Source/oca/top_user_audit_log
  Zehntech → Source/oca/zehntech_auditlogs
  XB       → addons/xb_audit_trail</pre>
</div>

<h2>3. Ma trận tính năng</h2>
<div class="card">
<table>
<tr><th>Tính năng</th><th>OCA</th><th>Inom</th><th>Top</th><th>Zehntech</th></tr>
{feat_rows}
</table>
</div>

<h2>4. Chất lượng mã nguồn</h2>
<div class="card">
<table>
<tr><th>Module</th><th>Version</th><th>License</th><th>File .py</th><th>Dòng PY</th><th>XML</th><th>JS</th><th>Tests</th><th>Depends</th></tr>
{code_rows}
</table>
</div>

<h2>5. Kết quả benchmark (res.partner)</h2>
<div class="card">
<table>
{bench_table_head}
{bench_rows}
</table>
<p class="sub" style="margin-top:.5rem;font-size:.85rem">Một model duy nhất. Audit chỉ đo pha <strong>create</strong> ở quy mô lớn; mỗi mức chạy trên DB đã dọn log/partner cùng tag.</p>
</div>

<h2>5b. Dung lượng PostgreSQL (sau benchmark)</h2>
<div class="card">
<table><tr><th>Module</th><th>Bảng lớn nhất (top 4)</th></tr>{db_rows}</table>
</div>

<div class="callout">{porting_note}</div>

<h2>6. Điểm so sánh có trọng số</h2>
<div class="card">
<p>Trọng số: Performance 25% · Audit coverage 20% · Maintain 15% · UX 15% · Extensibility 10% · Compliance 10% · License 5%</p>
<h3>{perf_label}</h3>
<table><tr><th>Module</th><th>Điểm</th><th></th></tr>{rows_scores('performance', perf)}</table>
<h3>Audit coverage (tính năng)</h3>
<table><tr><th>Module</th><th>Điểm</th><th></th></tr>{rows_scores('audit', audit)}</table>
<h3>Maintainability</h3>
<table><tr><th>Module</th><th>Điểm</th><th></th></tr>{rows_scores('maint', maint)}</table>
<h3>UI / quản trị</h3>
<table><tr><th>Module</th><th>Điểm</th><th></th></tr>{rows_scores('ux', ux)}</table>
<h3>Mở rộng</h3>
<table><tr><th>Module</th><th>Điểm</th><th></th></tr>{rows_scores('ext', ext)}</table>
<h3>Compliance-ready</h3>
<table><tr><th>Module</th><th>Điểm</th><th></th></tr>{rows_scores('comp', comp)}</table>
<h3>License</h3>
<table><tr><th>Module</th><th>Điểm</th><th></th></tr>{rows_scores('lic', lic)}</table>
<h3>Tổng hợp</h3>
<table><tr><th>Module</th><th>Điểm / 100</th><th></th></tr>
{''.join(f"<tr><td>{labels.get(k)}</td><td><strong>{total[k]}</strong></td><td>{bar(total[k], colors.get(k))}</td></tr>" for k in sorted(total, key=total.get, reverse=True))}
</table>
</div>

<h2>7. Khuyến nghị theo use case CC1</h2>
<div class="card">
<table>
<tr><th>Use case</th><th>Đề xuất</th><th>Lý do</th></tr>
<tr><td>Production ERP — ổn định, OSS</td><td><strong>OCA auditlog</strong></td><td>AGPL, test sẵn, community maintain, overhead kiểm soát với rule fast log</td></tr>
<tr><td>Compliance + dashboard cho auditor</td><td><strong>InomERP</strong></td><td>Dashboard, field-level rule UI; cẩn thận read logging</td></tr>
<tr><td>Trace hành vi user (xem form, in, export)</td><td><strong>TopBusiness</strong></td><td>JS hooks view/print; rule per model</td></tr>
<tr><td>Alert email khi xóa/sửa nhạy cảm</td><td><strong>Zehntech</strong> hoặc custom trên OCA</td><td>Notification built-in; cân nhắc OPL license</td></tr>
</table>
</div>

<div class="callout warn">
<strong>Rủi ro cần theo dõi:</strong> (1) Bật log Read trên model phổ biến → DB phình nhanh.
(2) Zehntech OPL-1 không tương đương AGPL/LGPL cho redistribute.
(3) Mọi module hook <code>base</code> — cần monitor latency p95 trên sale.order / account.move thật.
</div>

<h2>8. Tái lập benchmark</h2>
<div class="card">
<pre>cd {project_root}
python3 benchmark/scripts/run_benchmark_scale.py --scales 1000,100000,300000,500000
python3 benchmark/scripts/run_benchmark_scale.py --only xb
python3 benchmark/scripts/build_report.py</pre>
</div>

<p style="margin-top:2rem;font-size:.8rem;color:#64748b">XBoss CC1 · Audit benchmark report · Odoo 17.0</p>
</body>
</html>"""


def main():
    bench = load_bench()
    analysis = load_json("module_analysis.json")
    if not analysis:
        import subprocess
        subprocess.run(["python3", str(ROOT / "scripts" / "analyze_modules.py")], check=True)
        analysis = load_json("module_analysis.json")
    html = build_html(bench, analysis)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(html, encoding="utf-8")
    print(f"Report: {REPORT}")


if __name__ == "__main__":
    main()

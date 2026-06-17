# Audit Benchmark Lab

So sánh module audit Odoo 17 trên Docker — nằm trong repo `cc1/ai-odoo-audit/benchmark/`.

## Modules

| Key | DB | Module |
|-----|-----|--------|
| `oca` | `audit_oca` | OCA `server-tools/auditlog` |
| `inom` | `audit_inom` | `inom_audit_trail` |
| `top` | `audit_top` | `top_user_audit_log` |
| `zehn` | `audit_zehn` | `zehntech_auditlogs` |
| `xb` | `audit_xb` | `xb_audit_trail` (local `../addons`) |

## Stack

- Odoo: http://127.0.0.1:8069
- Postgres: localhost:5448
- Mounts: `Source/oca` (4 module cũ) + `../addons` (xb_audit_trail)

## Chạy nhanh

```bash
cd /home/xboss-dev/Source/cc1/ai-odoo-audit/benchmark
bash scripts/init_databases.sh          # lần đầu: 5 DB
python3 scripts/run_benchmark_scale.py --scales 1000,100000,300000,500000
python3 scripts/build_report.py
```

Pipeline đầy đủ (4 bước cũ + báo cáo HTML):

```bash
bash scripts/run_all.sh
```

Chỉ benchmark XB:

```bash
cd /home/xboss-dev/Source/cc1/ai-odoo-audit
bash scripts/run_benchmark.sh --only xb
```

**Overhead % vs Odoo baseline** (rules OFF vs sync vs outbox @ 100k/200k/300k):

```bash
bash scripts/run_benchmark_overhead.sh
# hoặc: --scales 100000,200000,300000 --modes baseline_off,sync_on,outbox_on
```

Kết quả: `benchmark/results/benchmark_overhead_results.json`

**FULL write** (create + write `phone`, `log_mode=full`):

```bash
bash scripts/run_benchmark_overhead_full_write.sh
```

Kết quả: `benchmark/results/benchmark_overhead_full_write_results.json`

Báo cáo: [report/audit-comparison-report.html](report/audit-comparison-report.html)

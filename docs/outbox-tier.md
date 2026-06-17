# Tier 1 — Transactional Outbox

## Status

**Scaffold implemented, disabled by default.**

Default production path remains **Tier 0 sync writer** (direct `xb.audit.log` insert in the same transaction).

## When to enable

- Staging KPI gate fails (p95 latency on high-volume models)
- Preparing to split audit data to a dedicated database
- Need to decouple audit write latency from business transaction commit

## Feature flag

System parameter: `xb_audit_trail.use_outbox`

| Value | Behavior |
|-------|----------|
| `False` (default) | Sync write to `xb.audit.log` |
| `True` | Enqueue to `xb.audit.outbox`, cron relay to log |

### Enable via SQL

```sql
UPDATE ir_config_parameter
SET value = 'True'
WHERE key = 'xb_audit_trail.use_outbox';
```

Or: Settings → Technical → System Parameters.

## Outbox behavior

| Aspect | Detail |
|--------|--------|
| Model | `xb.audit.outbox` |
| Idempotency | `idempotency_key` prevents duplicate relay |
| Relay | Cron every ~1 minute, batch 500 |
| Retry | Max 5 attempts, then dead-letter state |
| HTTP metadata | Captured at **enqueue** time (inside Odoo request) |

## Health monitoring

When outbox is enabled, `GET /xb_audit/health` includes:

```json
{
  "status": "ok",
  "use_outbox": true,
  "active_rules": 12,
  "outbox": { "...": "stats from outbox_stats()" }
}
```

## Data files

- `addons/xb_audit_trail/data/outbox_data.xml` — cron + default parameter
- Tests: `addons/xb_audit_trail/tests/test_audit_outbox.py`

## Benchmark

Compare sync vs outbox overhead:

```bash
bash scripts/run_benchmark_overhead.sh
# scales: 100000,200000,300000 — modes: baseline_off, sync_on, outbox_on
```

Results: `benchmark/results/benchmark_overhead_results.json`

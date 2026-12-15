# CRM Lifecycle ETL

Reproducible, config-driven ETL pipeline that cleans raw CRM extracts, deduplicates leads, re-points child records, scores engagement, routes every lead to one lifecycle stage and owning team with full decision traces, loads a DuckDB warehouse idempotently, and generates team work queues plus an offline Control Room dashboard.

## Prerequisites
- Python **3.9+** (tested on Python 3.11.5)
- `git` (optional, for clean checkout)

## Quick Start (5 Commands)

```bash
# 1. Create and activate virtual environment, then install dependencies
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1   (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt

# 2. Run automated tests
pytest -q

# 3. Run the ETL pipeline for the reference date (never reads system clock)
python -m src.pipeline --as-of 2026-11-16

# 4. Run Part C analytics SQL & rule-change impact simulator (v1.0 -> v1.1)
python -m src.run_analytics
python -m src.simulate --as-of 2026-11-16 --from-rules config/rules.yaml --to-rules config/rules_v1_1.yaml

# 5. Generate the offline Control Room HTML dashboard (double-click to open)
python -m src.control_room --as-of 2026-11-16
```

*(Note: Re-running `python -m src.pipeline --as-of 2026-11-16` is completely idempotent—warehouse table counts and output CSV SHA-256 checksums remain identical.)*

## Outputs Produced
| Output | Description |
|---|---|
| `output/crm.duckdb` | DuckDB warehouse (`stg_*`, `clean_*`, `lead_id_map`, `lead_score`, `lead_lifecycle`, `lead_decision_trace`, `lead_lifecycle_snapshot`, `rule_change_impact`, `rejects`, `run_log`, `run_health`) |
| `output/queues/<team>.csv` | One ranked work-queue CSV per configured team (11 teams, including 0-lead teams with headers) |
| `output/rejects.csv` | All 33 quarantined rows with `reason_code`, `reason_text`, and raw JSON |
| `output/run_summary.md` | Stage counts, rejects breakdown, stage/team totals, duplicate merges, sample traces, and idempotency proof |
| `sql/analytics_results.md` | Executed results for all 5 Part C analytics questions |
| `output/rule_change_impact.csv` | Leads that move stage/team when `sql_threshold` shifts `60 -> 70` (`v1.0 -> v1.1`) |
| `output/control_room.html` | Single self-contained offline dashboard (inline CSS/JS, light/dark themes, zero external calls) |
| `output/demo/run_health_demo.csv` | Isolated `--as-of 2026-11-17` run-health drift demo vs `2026-11-16` (generated from `output/demo/demo.duckdb`, leaving `output/crm.duckdb` untouched) |
| `output/demo/stage_transitions_demo.csv` | Isolated `2026-11-16 -> 2026-11-17` stage-movement transition counts from `stage_transitions` view |

### Isolated Run-Health & Stage-Movement Demo (`2026-11-17`)
To preview run-health drift and daily stage transitions without touching the official `2026-11-16` warehouse or queues, run `src.pipeline` with `--as-of 2026-11-17` against a separate DuckDB copy (`output/demo/demo.duckdb`, gitignored):
```bash
cp output/crm.duckdb output/demo/demo.duckdb
python -m src.pipeline --as-of 2026-11-17 --db output/demo/demo.duckdb --out output/demo/tmp_out
```
The exported demo results live in [output/demo/run_health_demo.csv](output/demo/run_health_demo.csv) and [output/demo/stage_transitions_demo.csv](output/demo/stage_transitions_demo.csv).

## Key Documentation
- [docs/lifecycle_design.md](docs/lifecycle_design.md) — Part A lifecycle stages, entry conditions, team ownership, precedence, and business assumptions
- [docs/data_quality_rules.md](docs/data_quality_rules.md) — Field-level DQ rules, quarantine policy, and deterministic deduplication policy
- [config/rules.yaml](config/rules.yaml) — All thresholds, activity weights, decay buckets, precedence rules, canonical maps, and trust/ranking weights
- [sql/schema.sql](sql/schema.sql) — DuckDB DDL and idempotency strategy
- [sql/analytics.sql](sql/analytics.sql) & [sql/analytics_plan.md](sql/analytics_plan.md) — Part C SQL definitions and queries
- [docs/decisions.md](docs/decisions.md) — Assumptions, trade-offs, and Part D production operations playbook
- [docs/test_plan.md](docs/test_plan.md) & [docs/differentiators.md](docs/differentiators.md) — Test matrix and differentiator specifications

## What Makes This Solution Different
- **Full Decision Trace (`lead_decision_trace`):** Every clean lead is evaluated against all 14 ordered rules with exact facts stored as JSON plus a `"why not"` explanation for the closest missed higher-precedence rule.
- **Non-Destructive Rule-Change Simulator (`src.simulate`):** Previews how config changes (`sql_threshold: 60 -> 70`) move leads across stages and teams (`rule_change_impact`) without overwriting historical `v1.0` results.
- **Data Trust Score (`0–100`):** Quantifies record reliability per lead from cleaning fixes, missing fields, duplicate conflicts, ambiguous dates, and rejected/backdated children (`trust_breakdown`).
- **Deterministic Ranked Team Queues:** Ranks leads within each team via a configurable composite `priority_score` (urgency, value, engagement score, trust) with deterministic tie-breaks (`lead_id ASC`).
- **Offline Control Room (`output/control_room.html`):** Self-contained, double-click HTML dashboard with stage funnel, workload matrix, rejects summary, run-health flags, rule impact, and searchable lead trace inspector.
- **Run Health & Stage Snapshots:** Detects row-count, reject-rate, and stage-mix drift across runs (`run_health`) and tracks daily stage movements (`lead_lifecycle_snapshot` / `stage_transitions`).

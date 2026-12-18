# CRM Lifecycle ETL

A config-driven ETL pipeline that cleans raw CRM extracts, deduplicates
leads, re-points child records, scores engagement, routes every clean
lead to one lifecycle stage and one owning team, loads a DuckDB
warehouse idempotently, and writes one work queue per team plus the
Part C analytics.

> Data is synthetic. This repository is private and shared only with the
> reviewer.

## Start here
1. `docs/lifecycle_design.md` - lifecycle stages, ownership, precedence
2. `output/run_summary.md` - row counts, rejects, stage and team totals
3. `sql/analytics_results.md` - answers to the five Part C questions

## Quick start (Python 3.9+)
```bash
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1  |  macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
pytest -q                                     # all tests pass
python -m src.pipeline --as-of 2026-11-16     # "today" is a parameter, never the system clock
python -m src.run_analytics                   # writes sql/analytics_results.md
```
Re-running the pipeline is idempotent: table row counts and queue file
checksums stay identical.

Optional extras:
```bash
python -m src.simulate --as-of 2026-11-16 --from-rules config/rules.yaml --to-rules config/rules_v1_1.yaml
python -m src.sensitivity --as-of 2026-11-16
python -m src.control_room --as-of 2026-11-16   # then open output/control_room.html (works offline)
```

## Result at a glance (as of 2026-11-16)
259 leads extracted -> 250 clean -> 240 after dedupe (10 merged);
33 records quarantined, each with a reason in `output/rejects.csv`;
all 240 routed to exactly one stage and one team across 11 team queues.

## What makes this different
- **Explainable routing:** every lead carries a plain-English reason, a
  "why not" for the closest missed rule, a next step, and a full
  14-rule decision trace.
- **Safe rule changes:** a simulator shows exactly which leads move when
  a threshold changes (SQL 60 -> 70 moves 9 leads) without overwriting
  history; rules are versioned in `config/rules.yaml`.
- **Cost of dirty data:** rejects are linked to business impact
  (`output/dq_impact.csv`), not just counted.

## Where each part lives
| Part | Location |
|---|---|
| A - Lifecycle design | [docs/lifecycle_design.md](docs/lifecycle_design.md), [config/rules.yaml](config/rules.yaml) |
| B - ETL pipeline | `src/` (extract, clean, dedupe, score, rules, load, pipeline); queues in `output/queues/`; rejects in [output/rejects.csv](output/rejects.csv) |
| C - Analytics | [sql/analytics.sql](sql/analytics.sql), [sql/analytics_results.md](sql/analytics_results.md) |
| D - Tests and operations | `tests/`, [docs/decisions.md](docs/decisions.md), [docs/test_plan.md](docs/test_plan.md) |
| Traceability | [docs/assignment_traceability.md](docs/assignment_traceability.md), [docs/solution_overview.md](docs/solution_overview.md), [docs/ai_usage.md](docs/ai_usage.md) |

## Additional features (beyond the brief)
Decision trace and next step, rule-change simulator, sensitivity sweep,
data trust score and ranked queues, cost of dirty data, offline Control
Room, run-health drift check with an isolated 2026-11-17 demo in
`output/demo/`. Details are in `docs/differentiators.md`.
(`output/crm.duckdb` is generated locally and gitignored.)

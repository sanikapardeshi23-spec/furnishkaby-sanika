# Assignment Traceability Matrix

Honest requirement-by-requirement mapping against `ASSIGNMENT.md` and the `crm_lifecycle_etl/README.md` submission checklist.

## 1. Core Tasks (`ASSIGNMENT.md`)

| Requirement | Status | Proving File or Command | Notes |
|---|---|---|---|
| **Part A.1:** Lifecycle stages + entry conditions from real columns | **DONE** | [docs/lifecycle_design.md](lifecycle_design.md), [config/rules.yaml](../config/rules.yaml) | 14 ordered rules covering 11 stages + `Needs_Review` catch-all; PQL/trial dropped (no usage data). |
| **Part A.2:** Team ownership, why, and precedence / tie-breaking | **DONE** | [docs/lifecycle_design.md](lifecycle_design.md) | 11 teams, SLAs, priorities, adjacent-pair justifications, and `secondary_flags`. |
| **Part A.3:** At least 3 assumed business rules + questions for business | **DONE** | [docs/lifecycle_design.md](lifecycle_design.md) | 7 explicit assumptions with impact-if-wrong and business questions. |
| **Part B.1:** Extract the 5 CSV extracts | **DONE** | [src/extract.py](../src/extract.py) (`stg_*` tables) | Reads strictly as strings (`dtype=str`, `keep_default_na=False`, `utf-8-sig`), adds `source_file`/`source_row_id`. |
| **Part B.2a:** Validate & clean fields (email, phone, dates, amounts, country, status) | **DONE** | [src/clean.py](../src/clean.py), [docs/data_quality_rules.md](data_quality_rules.md) | Pure field functions; preserves `.example.com`; E.164 phones; `DD/MM/YYYY` ambiguity flagged. |
| **Part B.2b:** Deduplicate leads & keep child records attached | **DONE** | [src/dedupe.py](../src/dedupe.py) (`lead_id_map`) | Email-then-phone clustering (`250 -> 240`), re-points all 4 child tables (`20` activities re-pointed). |
| **Part B.2c:** Quarantine unusable records with reason (no silent drops) | **DONE** | [output/rejects.csv](../output/rejects.csv), `rejects` table | `33` rejects logged with `reason_code`, `reason_text`, `raw_record`; `rows_in == out + rejected` asserted. |
| **Part B.2d:** Build lead score from activity data + justify weights | **DONE** | [src/score.py](../src/score.py), [config/rules.yaml](../config/rules.yaml) | Frequency-calibrated weights (`demo_request=35` .. `web_visit=5`), per-type caps, recency decay. |
| **Part B.3:** Classify & route every clean lead to 1 stage, 1 team, priority, reason | **DONE** | [src/rules.py](../src/rules.py) (`lead_lifecycle`) | All `240` clean leads routed with zero nulls; `Needs_Review` safety net included. |
| **Part B.4:** Load warehouse tables + 1 work-queue CSV per team | **DONE** | [src/load.py](../src/load.py), [sql/schema.sql](../sql/schema.sql), `output/queues/*.csv` | 19 DuckDB base tables + `stage_transitions` view; all 11 team CSVs written (including 0-lead `revops_manual_review.csv`). |
| **Part B.5:** Idempotent execution + row counts logged at every stage | **DONE** | [src/pipeline.py](../src/pipeline.py), [src/logging_utils.py](../src/logging_utils.py) | `DELETE`-then-`INSERT` by `(as_of_date, rules_version)` + `run_log`; double-run checksums identical. |
| **Part C.1:** SQL Q1 — Leads per lifecycle stage | **DONE** | [sql/analytics.sql](../sql/analytics.sql), [sql/analytics_results.md](../sql/analytics_results.md) | `Subscriber` (70) down to `MQL` (3); verified against pandas in `tests/test_analytics.py`. |
| **Part C.2:** SQL Q2 — Workload per team and priority | **DONE** | [sql/analytics.sql](../sql/analytics.sql), [sql/analytics_results.md](../sql/analytics_results.md) | Counts and average `priority_score` across all active `(team, priority)` pairs. |
| **Part C.3:** SQL Q3 — CLV in renewal window (`90d`) | **DONE** | [sql/analytics.sql](../sql/analytics.sql), [sql/analytics_results.md](../sql/analytics_results.md) | `$423,000` across `12` customers (`$298,000` in `Renewals`, `$125,000` held by `Service`). |
| **Part C.4:** SQL Q4 — Best lead source by share of SQL-or-better | **DONE** | [sql/analytics.sql](../sql/analytics.sql), [sql/analytics_results.md](../sql/analytics_results.md) | `Paid Search` (`67.65%`, `23/34`); minimum-volume caveat (`>= 10`) enforced. |
| **Part C.5:** SQL Q5 — Customers with high-severity open ticket by value | **DONE** | [sql/analytics.sql](../sql/analytics.sql), [sql/analytics_results.md](../sql/analytics_results.md) | `7` customers ranked `$120,000` (`L0118`) down to `$5,000` (`L0123`) using pre-aggregated CTEs. |
| **Part D.1:** Automated tests (routing rules, cleaning logic, pipeline) | **DONE** | `pytest -q` (`tests/test_*.py`) | `46` unit and integration tests passing. |
| **Part D.2:** Nightly ops, bad-run detection, rule changes without rewriting history | **DONE** | [docs/decisions.md](decisions.md), [src/health.py](../src/health.py), [src/simulate.py](../src/simulate.py) | Full ops playbook + implemented `run_health` drift checks and `v1.0 -> v1.1` simulator. |

## 2. Stretch Items (`ASSIGNMENT.md`)

| Stretch Item | Status | Proving File or Command | Notes |
|---|---|---|---|
| Incremental loading (only changed records) | **MISSING** | [docs/decisions.md](decisions.md) | Intentionally skipped for 4–6h scope; full daily snapshot + scaling path documented in `decisions.md`. |
| Rule table in configuration instead of code | **DONE** | [config/rules.yaml](../config/rules.yaml), [src/config.py](../src/config.py) | All thresholds, weights, decay, canonical maps, and precedence live in YAML. |
| Daily snapshots showing stage movement over time | **DONE** | `lead_lifecycle_snapshot`, `stage_transitions` view, [output/demo/stage_transitions_demo.csv](../output/demo/stage_transitions_demo.csv) | Demonstrated via isolated `2026-11-16 -> 2026-11-17` run in `output/demo/demo.duckdb`. |

## 3. Deliverables & Submission Checklist (`README.md`)

| Deliverable / Checklist Item | Status | Proving File or Command | Notes |
|---|---|---|---|
| `README.md` setup & run in a few commands | **DONE** | [README.md](../README.md) | Verified from a clean `git clone` + fresh `venv`. |
| `docs/lifecycle_design.md` (Part A) | **DONE** | [docs/lifecycle_design.md](lifecycle_design.md) | Complete Part A design. |
| Pipeline code and tests | **DONE** | `src/*.py`, `tests/test_*.py` | `46` tests passing. |
| `sql/analytics.sql` with results | **DONE** | [sql/analytics.sql](../sql/analytics.sql), [sql/analytics_results.md](../sql/analytics_results.md) | Executed via `python -m src.run_analytics`. |
| Sample outputs (team queues + rejects) | **DONE** | `output/queues/*.csv`, [output/rejects.csv](../output/rejects.csv) | `11` team queues + `33`-row rejects CSV committed; `*.duckdb` gitignored. |
| `docs/decisions.md` (assumptions, trade-offs, more time) | **DONE** | [docs/decisions.md](decisions.md) | Includes Part D ops and score-cap analysis. |
| Private repo, no credentials/tokens/personal data committed | **DONE** | [.gitignore](../.gitignore), history scan | Synthetic data only; `0` secrets, `0` `.env`, `0` `*.duckdb` tracked. |

## 4. Additional Features Beyond the Brief

| Feature | Status | Proving File | Notes |
|---|---|---|---|
| 14-rule `lead_decision_trace` + `why_not` + `next_step` | **DONE** | [src/rules.py](../src/rules.py), [src/next_step.py](../src/next_step.py) | Explains winning rule, closest missed rule, and next milestone. |
| Rule-change impact simulator (`v1.0 -> v1.1`) | **DONE** | [src/simulate.py](../src/simulate.py), [output/rule_change_impact.csv](../output/rule_change_impact.csv) | `9` leads move `SQL -> MQL` (`60 -> 70`) without altering `v1.0` history. |
| Data trust score (`0–100`) & breakdown | **DONE** | [src/trust.py](../src/trust.py) | Min `60`, avg `84.35`, max `100` across `240` leads. |
| Composite queue ranking (`priority_score` + `queue_rank`) | **DONE** | [src/ranking.py](../src/ranking.py) | Dense deterministic `1..N` rank per team. |
| Threshold sensitivity sweep + fragility summary | **DONE** | [src/sensitivity.py](../src/sensitivity.py), [output/sensitivity.csv](../output/sensitivity.csv) | Sweeps `sql_threshold` and `mql_threshold` without mutating DB. |
| Cost of dirty data (`dq_impact.csv`) | **DONE** | [src/dq_cost.py](../src/dq_cost.py), [output/dq_impact.csv](../output/dq_impact.csv) | Quantifies `$18,000` orphan order risk and unrouted `T00082`. |
| Offline self-contained Control Room HTML | **DONE** | [src/control_room.py](../src/control_room.py), [output/control_room.html](../output/control_room.html) | Zero external network/scripts, XSS-escaped, light/dark theme. |

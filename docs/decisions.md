# Architecture Decisions, Assumptions & Trade-offs

## 1. Key Assumptions
- **Reference date (`--as-of 2026-11-16`):** All relative calculations (`days_to_renewal`, `days_since_latest_order`, activity recency decay, future-date checks) use `--as-of` strictly; system clock is never read.
- **Renewal & contract state per customer:** Evaluated on `MAX(contract_end_date)` per deduplicated `lead_id`, preventing already-renewed customers (`L0058`, `L0103`, `L0148`, `L0218`) from being misclassified as lapsed.
- **Child dates earlier than `leads.created_date`:** Retained and flagged (`EVENT_BEFORE_LEAD_CREATED`) rather than rejected, because `52.94%` of orders precede `leads.created_date` (indicative of CRM backfill/import timing).
- **Synthetic `.example.com` email domains:** Retained because `250/259` raw leads use `<company-slug>.example.com` as synthetic test data; only syntactically broken or blank emails are quarantined.
- **Slash date convention:** Ambiguous `NN/NN/YYYY` strings (`both parts <= 12`) are parsed as `DD/MM/YYYY` per `DATA_DICTIONARY.md` and flagged (`AMBIGUOUS_DATE`).
- **Orphan records:** `O00067` (`L7771`), `O00068` (`L7772`), `T00082` (`L7773`), and `6` orphan activities (+ `5` activities on quarantined `L8000`–`L8004`) are quarantined in `rejects` to preserve warehouse referential integrity while alerting ops.

## 2. Trade-offs
- **First-match-wins precedence + `secondary_flags` vs multi-queue routing:** Guaranteeing one owning team eliminates conflicting outreach (e.g., Service blocking Renewals on `L0123`/`L0139`/`L0175`) while `secondary_flags` preserves cross-team context.
- **Config-driven rules (`config/rules.yaml`) vs hardcoded Python `if/else`:** Isolating thresholds, weights, canonical maps, and precedence order in YAML enables non-destructive `v1.0` → `v1.1` impact simulation (`rule_change_impact`).
- **DuckDB local file warehouse vs SQLite:** DuckDB supports analytical window functions (`ARG_MAX`, `LAG`, `STRING_AGG`) cleanly for Part C and stage transitions while remaining zero-config and serverless.
- **Fix-and-flag vs strict quarantine:** Keeps leads with missing `phone` (`31.66%`) or `company_size` (`6.95%`) routable via email while quantifying record reliability via `trust_score (0–100)`.
- **Lead score cap at `100` (`max_lead_score = 100`) and queue ranking:** On `2026-11-16`, the score distribution across `240` clean leads is `0` (`28`), `1–19` (`93`), `20–59` (`41`), `60–69` (`9`), `70–99` (`35`), and `100` (`34` leads: `11` SQL Inside Sales, `10` Opportunity Enterprise, `7` Opportunity Inside, `6` SQL Enterprise). Capping `lead_score` at `100` prevents hyper-active leads from unboundedly dominating `priority_score`; once capped (`0.20 * 100 = 20.0` pts), queue ranking still differentiates those `34` leads cleanly via priority tier (`0.40 * urgency`), deal/company value (`0.30 * value`), `trust_score` (`0.10 * trust`), and deterministic `lead_id ASC` tie-breaking (e.g., the `6` capped Enterprise SQL leads spread from `priority_score = 98.5` down to `71.5`).

## 3. Production Operations (Part D)

### Nightly Production Run
- **Scheduling & Determinism:** Schedule via Airflow / Prefect / cron at `02:00 UTC`, passing the logical execution date explicitly via `--as-of {{ ds }}` so backfills and retries are deterministic and never depend on wall-clock time.
- **Input Arrival & Integrity Checks:** Before launching ETL, verify all five CSVs exist for the batch date, are non-empty (or explicitly flagged if empty), and validate schema headers (`extract.py` raises immediately on missing columns).
- **Locking & Retries:** Use a file/orchestrator mutex keyed by `crm_etl_warehouse` (because DuckDB allows a single writer process) to block overlapping runs. Wrap extraction/load in up to 3 retries with exponential backoff; atomic DuckDB transactions (`BEGIN` / `COMMIT` / `ROLLBACK`) ensure partial failures leave zero half-written state.
- **Alerting:** Route `WARN` statuses from `run_health`, unhandled exceptions, and high-severity orphan tickets (`ORPHAN_TICKET`, `ORPHAN_ORDER`) to an ops Slack channel / PagerDuty webhook after transaction commit.

### Detecting a Bad Run
1. **Hard Stage Reconciliation Assertions:** Every clean step asserts `rows_in == rows_out + rows_rejected` and every clean lead produces exactly 1 row in `lead_lifecycle` and 14 rows in `lead_decision_trace`. Any mismatch aborts before publishing queues.
2. **Run Health Drift Checks (`run_health`):** Compares each run against the latest prior `as_of_date` (never against itself on re-runs):
   - Reject rate `> 10.0%` (`max_reject_rate_pct`) → `WARN`
   - Clean lead or stage count shift `> ±25.0%` (`max_row_count_drift_pct`) → `WARN`
   - Stage mix shift `> ±15.0` percentage points (`max_stage_mix_drift_pct`) → `WARN`
3. **Quarantine Gate:** In production, treat `WARN` on `reject_rate_pct > 20%` or `clean_lead_count == 0` as a circuit breaker that halts downstream CRM queue sync until an engineer inspects `rejects.csv`.

### Handling a Rule Change Without Rewriting History
1. **Immutable Config Versions:** Save candidate changes in a new versioned YAML (e.g., `config/rules_v1_1.yaml` with `rules_version: "v1.1"`, `sql_threshold: 70`), leaving `config/rules.yaml` (`v1.0`) intact in Git.
2. **Pre-Flight Impact Simulation:** Run `python -m src.simulate --as-of 2026-11-16 --from-rules config/rules.yaml --to-rules config/rules_v1_1.yaml` to inspect `rule_change_impact` (`SQL -> MQL: 9`) and review affected leads before rollout.
3. **Version-Keyed Storage:** `lead_score`, `lead_lifecycle`, `lead_decision_trace`, and `lead_lifecycle_snapshot` are keyed by `(as_of_date, rules_version)`. Deploying `v1.1` only inserts `v1.1` rows; all historical `v1.0` rows remain queryable and auditable.
4. **Historical Replay:** Any past date can be re-evaluated under either `v1.0` or `v1.1` by passing `--as-of <YYYY-MM-DD> --rules <path>`.

### Incremental Loading & Scaling Thoughts (What Was Not Built)
- **Incremental CDC / Watermarks:** This implementation processes full daily CSV snapshots idempotently via `DELETE`-then-`INSERT` scoped to `(as_of_date, rules_version)`—ideal at CRM scales under ~500k rows because all cross-table aggregates (`MAX(contract_end_date)`, activity decay) stay trivially consistent.
- **Scaling Beyond 1M+ Leads:** Replace Python `iterrows()` loops in `src/clean.py` and `src/rules.py` with vectorized DuckDB SQL / Polars transformations, store `lead_decision_trace` partitioned by `as_of_date` in Parquet rather than a single local file, and ingest upstream CRM changes incrementally via `updated_at` watermarks merged into a daily snapshot table.

## 4. What I Would Do With More Time
- Add `closed_date` and `order_status` upstream extractions to compute ticket SLA breach rates and net vs churned ARR.
- Add product usage / trial telemetry to support a true Product-Qualified Lead (`PQL`) stage.
- Expand `stage_transitions` reporting in the offline Control Room when multi-day batch history accumulates.

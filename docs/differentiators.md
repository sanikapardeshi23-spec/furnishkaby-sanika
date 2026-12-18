# Differentiating Features Specification (Design Only)

All identifiers, tables, and thresholds match [config/rules.yaml](../config/rules.yaml) and [sql/schema.sql](../sql/schema.sql).

---

## Tier Summary & 4–6 Hour Effort Budget

| Feature | Tier | Est. Effort | Fits in 4–6h Box? | Fallback / Cut Policy |
|---|---|---:|---|---|
| Core ETL + Tests + Analytics SQL + Docs | **CORE** | ~2.5h | Yes (mandatory) | Never cut |
| a) Decision trace + "why not" explanation | **MUST** | ~0.5h | Yes | Included in core router loop |
| b) Rule-change impact simulator (`v1.0` → `v1.1`) | **MUST** | ~0.5h | Yes | Re-runs pure router function on clean feature view |
| c) Data trust score (`0–100`) + breakdown | **MUST** | ~0.4h | Yes | Computed during DQ + dedupe pass |
| d) Queue ranking within each team (`priority_score`) | **SHOULD** | ~0.4h | Yes (~4.3h cumulative) | Cut to tier+ID sort if behind |
| e) Offline Control Room HTML (`output/control_room.html`) | **SHOULD** | ~0.6h | Yes (~4.9h cumulative) | Cut charts/extra tabs; keep tables |
| f) Run health drift check (`run_health`) | **SHOULD** | ~0.4h | Yes (~5.3h cumulative) | Keep basic reject-rate check only |
| g) Stage movement snapshots (`lead_lifecycle_snapshot`) | **IF TIME** | ~0.5h | Optional (~5.8h) | Built (`stage_transitions` view + `2026-11-17` demo) |
| h) Threshold sensitivity sweep (`src/sensitivity.py`) | **BEYOND BRIEF** | ~0.3h | Yes | Config-driven sweep without DB mutation |
| i) Trace-derived `next_step` column (`src/next_step.py`) | **BEYOND BRIEF** | ~0.3h | Yes | Actionable next milestone per lead |
| j) Cost of dirty data (`src/dq_cost.py`, `dq_impact.csv`) | **BEYOND BRIEF** | ~0.2h | Yes | Quantifies `$18,000` orphan order risk & lost signals |

**Confirmation:** Core + all three **MUST** features total ~3.9 hours, comfortably inside the 4–6 hour time box, leaving ~1.5–2 hours for the **SHOULD** features. If anything slips, cut **(g)** first, then simplify **(e)** to static summary tables, keeping **(a)–(c)** intact.

---

## Feature Specifications

### (a) Decision Trace + "Why Not" Explanation — **MUST**
- **Purpose:** Full auditability of why every lead received its stage and why it missed higher-precedence stages.
- **Inputs:** Clean deduplicated lead feature record + `precedence_rules` from `config/rules.yaml`.
- **Outputs:**
  - `lead_decision_trace` rows (`14` rows per clean lead: one per rule in `precedence_rules`), with `evaluated` (`TRUE` up to and including first match, or `TRUE` for all rules to populate `secondary_flags`), `matched` (`TRUE`/`FALSE`), and `facts_json` (actual numbers/dates evaluated).
  - A concise `why_not` string attached to `lead_lifecycle.reason` for the closest higher-precedence rule missed (e.g., `"Not SQL: score 54 vs threshold 60"` or `"Not Renewal_Window: 142d left vs 90d window"`).
- **Algorithm:** Evaluate all 14 predicates independently on every lead so both `secondary_flags` and `lead_decision_trace` are complete. The lowest `rule_order` with `matched = TRUE` wins `stage`/`team`. For `"why not"`, check the closest non-matching rule in the same branch (Customer vs Non-Customer) and format the numeric gap.
- **Edge cases:** Clean lead matching none of Rules 01–13 hits `RULE_14_NEEDS_REVIEW` (`matched=TRUE`), guaranteeing every lead has exactly one winning rule.
- **Tests needed:** Trace row count == `clean_leads * 14`; exactly one winning rule per lead matching `lead_lifecycle.stage`; `why_not` formats threshold gap accurately for `score = 54` vs `60`.

### (b) Rule-Change Impact Simulator — **MUST**
- **Purpose:** Quantify how a proposed config change (demo: `sql_threshold` `60 → 70` in `v1.1`) shifts leads across stages and teams **without overwriting** `v1.0` results.
- **Inputs:** Clean feature table for `as_of_date`, baseline rules (`v1.0`), candidate rules (`v1.1`).
- **Outputs:** Rows appended to `rule_change_impact (from_version, to_version, lead_id, old_stage, new_stage, old_team, new_team)` + transition count summary (`SQL -> MQL: 9`).
- **Algorithm:** Run the pure deterministic classifier twice in memory (`v1.0` and `v1.1`) against the same clean feature snapshot; emit diff rows wherever `(old_stage, old_team) != (new_stage, new_team)`. Store both `v1.0` and `v1.1` or keep `v1.0` untouched in `lead_lifecycle` keyed by `(as_of_date, rules_version)`.
- **Edge cases:** Zero-diff rule change writes 0 rows cleanly; re-running simulation deletes existing `(from_version, to_version)` rows before insert for idempotency.
- **Tests needed:** `60 → 70` moves only leads with `score` in `60..69` and non-`Qualified` status (`SQL -> MQL`), leaving `v1.0` `lead_lifecycle` rows unchanged.

### (c) Data Trust Score (`0–100`) — **MUST**
- **Purpose:** Give downstream reps and analytics a quantified measure of record reliability.
- **Inputs:** Raw + DQ flags per lead + dedupe conflict flags + `trust_score.penalties` in `config/rules.yaml`.
- **Outputs:** `trust_score` (`INT`, `0..100`) and `trust_breakdown` (`TEXT`/JSON list of applied penalties) in `lead_lifecycle` / `clean_leads`.
- **Formula:**
  $$\text{trust\_score} = \max\left(0,\; 100 - \sum_{p \in \text{triggered penalties}} \text{penalty}[p]\right)$$
  Penalties (`rules.yaml`): `missing_phone (-10)`, `missing_company_size (-10)`, `missing_owner (-5)`, `missing_country_or_industry (-5)`, `unnormalised_email_or_case (-5)`, `ambiguous_slash_date (-10)`, `duplicate_merged_conflict (-15)`, `event_before_lead_created (-10)`, `excluded_future_activity (-5)`.
- **Edge cases:** Multiple penalties stacking beyond `100` floor cleanly at `0`; clean untouched lead scores `100`.
- **Tests needed:** Bounds check (`0 <= trust_score <= 100` for all leads); exact penalty arithmetic on known dirty lead vs clean lead.

### (d) Queue Ranking Within Each Team — **SHOULD**
- **Purpose:** Sort each team's CSV work queue so reps work the highest-impact leads first.
- **Inputs:** `priority` tier (`P1..P4`), `clv_usd` / `open_opp_amount` / `company_size` proxy, `lead_score`, `trust_score`, and `queue_priority` weights from `config/rules.yaml`.
- **Formula:**
  $$\text{priority\_score} = 0.40 \cdot U + 0.30 \cdot V + 0.20 \cdot S + 0.10 \cdot T$$
  where:
  - $U$: base urgency (`P1=100, P2=70, P3=40, P4=15`), plus `+10` (capped at `100`) if `days_to_renewal <= 30` or ticket `status = 'Escalated'`.
  - $V$: $\min(100, 100 \cdot \text{value\_usd} / 120000)$ where `value_usd` = `clv_usd` (customers), `max_open_opp_amount` (opps), or `company_size * 40` proxy (max `$120,000` cap).
  - $S$: `lead_score` (`0..100`).
  - $T$: `trust_score` (`0..100`).
- **Deterministic Tie-Breaks:** `ORDER BY priority_tier ASC (P1<P2<P3<P4), priority_score DESC, value_usd DESC, lead_id ASC`, assigning `queue_rank = 1, 2, ...` per team.
- **Edge cases:** Leads with `$0` value and `0` score still rank deterministically via `U`, `T`, and `lead_id`.
- **Tests needed:** Deterministic rank across repeated runs; `P1` always ranks above `P2` within the same team.

### (e) Offline Control Room (`output/control_room.html`) — **SHOULD**
- **Purpose:** Zero-dependency executive & ops dashboard generated directly by the pipeline.
- **Inputs:** DuckDB warehouse tables (`lead_lifecycle`, `rejects`, `run_health`, `rule_change_impact`).
- **Outputs:** Single self-contained `output/control_room.html` (inline CSS + inline vanilla JS/SVG, zero CDN links, zero external fonts, zero network calls, zero login).
- **Capabilities:** Double-click runnable (`file://`), automatic light/dark theme support via `@media (prefers-color-scheme: dark)` CSS variables, interactive team filter, stage funnel counts, Team × Priority workload matrix, rejects by `reason_code`, top-N queue preview per team with `reason` text, `run_health` drift alerts, and `rule_change_impact` transition table.
- **Tests needed:** HTML generation smoke test asserting no `http://` or `https://` script/link tags and presence of expected sections.

### (f) Run Health Drift Check — **SHOULD**
- **Purpose:** Catch silent upstream schema/volume regressions before bad queues go to Sales.
- **Inputs:** Current run metrics (`clean_lead_count`, `reject_rate_pct`, per-stage share `%`) and latest prior `as_of_date` metrics in `run_health`.
- **Algorithm:** Compute `drift_pct = current - previous` (percentage-point diff for shares, relative `%` diff for counts). Flag `WARN` if `reject_rate_pct > 10%`, `|stage_mix_drift| > 15pp`, or `|row_count_drift| > 25%`.
- **Edge cases:** On the very first run (`previous_value IS NULL`), set `drift_pct = NULL` and `flag = 'NO_BASELINE'` (still checks absolute `reject_rate_pct > 10%`).
- **Tests needed:** First-run baseline test + synthetic 30% volume drop / 20% reject rate triggering `WARN`.

### (g) Stage Movement Snapshots — **IF TIME**
- **Purpose:** Track how leads progress across lifecycle stages over time without rewriting history.
- **Inputs:** `lead_lifecycle` outputs across two simulated `--as-of` dates (e.g., `2026-10-16` and `2026-11-16`).
- **Outputs:** `lead_lifecycle_snapshot` table + transition summary (`MQL -> SQL`, `Customer_Onboarding -> Customer_Active`, `Customer_Active -> Customer_Renewal_Window`).
- **Tests needed:** Running two `--as-of` dates preserves both snapshots independently in `lead_lifecycle_snapshot`.

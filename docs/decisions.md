# Architecture Decisions, Assumptions & Trade-offs

## 1. Key Assumptions
- **Reference date (`--as-of 2026-11-16`):** All relative calculations (`days_to_renewal`, `days_since_latest_order`, activity recency decay, future-date checks) use `--as-of` strictly; system clock is never read.
- **Renewal & contract state per customer:** Evaluated on `MAX(contract_end_date)` per deduplicated `lead_id`, preventing already-renewed customers (`L0058`, `L0103`, `L0148`, `L0218`) from being misclassified as lapsed.
- **Child dates earlier than `leads.created_date`:** Retained and flagged (`EVENT_BEFORE_LEAD_CREATED`) rather than rejected, because `52.94%` of orders precede `leads.created_date` (indicative of CRM backfill/import timing).
- **Synthetic `.example.com` email domains:** Retained because `250/259` raw leads use `<company-slug>.example.com` as synthetic test data; only syntactically broken or blank emails are quarantined.
- **Slash date convention:** Ambiguous `NN/NN/YYYY` strings (`both parts <= 12`) are parsed as `DD/MM/YYYY` per `DATA_DICTIONARY.md` and flagged (`AMBIGUOUS_DATE`).
- **Orphan records:** `O00067` (`L7771`), `O00068` (`L7772`), `T00082` (`L7773`), and `6` orphan activities are quarantined in `rejects` to preserve warehouse referential integrity while alerting ops.

## 2. Trade-offs
- **First-match-wins precedence + `secondary_flags` vs multi-queue routing:** Guaranteeing one owning team eliminates conflicting outreach (e.g., Service blocking Renewals on `L0123`/`L0139`/`L0175`) while `secondary_flags` preserves cross-team context.
- **Config-driven rules (`config/rules.yaml`) vs hardcoded Python `if/else`:** Slight upfront setup allows non-destructive `v1.0` → `v1.1` impact simulation (`rule_change_impact`) and clean separation of policy from engine code.
- **DuckDB local file warehouse vs SQLite:** DuckDB supports fast analytical window functions (`ROW_NUMBER`, `PERCENTILE`, `SUM OVER`) cleanly for Part C while remaining zero-config and serverless.
- **Fix-and-flag vs strict quarantine:** Keeps leads with missing `phone` (`31.66%`) or `company_size` (`6.95%`) routable via email while quantifying data reliability via `trust_score (0–100)`.

## 3. Production Operations (Part D)
- **TODO:** Complete nightly scheduling, bad-run detection alerting, and non-destructive rule-versioning playbook after pipeline implementation in Phase 3.

## 4. What I Would Do With More Time
- Add `closed_date` and `order_status` upstream extractions to compute ticket SLA breach rates and net vs churned ARR.
- Add product usage / trial telemetry to support a true Product-Qualified Lead (`PQL`) stage.
- Implement full SCD Type 2 lead attribute history and automated Slack/email webhook alerts from `run_health` and `rejects`.

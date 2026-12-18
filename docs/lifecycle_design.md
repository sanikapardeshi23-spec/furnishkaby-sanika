# CRM Lifecycle Design (Part A)

**Reference Date (`--as-of`):** `2026-11-16` | **Rules Version:** `v1.0` (matches [config/rules.yaml](../config/rules.yaml))

This document defines where every clean, deduplicated lead sits in the Furnishka customer lifecycle, which team owns it, why higher-priority states suppress lower-priority outreach, and what business rules we assumed where the raw data is silent.

---

## 1. Lifecycle Stages & Entry Conditions

Every stage below uses **only** columns present in the five extracts (`leads.csv`, `activities.csv`, `opportunities.csv`, `orders.csv`, `tickets.csv`). A lead with at least one row in `orders.csv` is a **customer** (`order_count >= 1`). Because `4` customers in the data (`L0058`, `L0103`, `L0148`, `L0218`) have both an expired 2025–2026 order and a renewed 2026–2027 order, contract currency is always measured from `MAX(contract_end_date)` per deduplicated customer.

| Order | `rule_id` | Stage | Meaning | Entry Condition (Exact Columns & Thresholds) | Data Needed |
|---:|---|---|---|---|---|
| 1 | `RULE_01_SERVICE_ESCALATION` | `Customer_Service_Risk` | Customer with an active high-severity support issue; sales & renewal emails must pause. | `order_count >= 1` AND `>= 1` ticket with `status IN ('Open','Pending','Escalated')` AND `severity = 'High'` | `orders`, `tickets` |
| 2 | `RULE_02_RENEWAL_WINDOW` | `Customer_Renewal_Window` | Healthy customer whose current subscription expires soon. | `order_count >= 1`, no open High ticket, `latest_contract_end_date >= as_of` AND `latest_contract_end_date <= as_of + 90 days` | `orders`, `tickets` |
| 3 | `RULE_03_ONBOARDING` | `Customer_Onboarding` | Newly converted customer still in initial implementation. | `order_count >= 1`, no open High ticket, `latest_contract_end_date > as_of + 90 days`, AND `(as_of - latest_order_date) <= 30 days` | `orders`, `tickets` |
| 4 | `RULE_04_ACTIVE_CUSTOMER` | `Customer_Active` | Steady-state paying customer outside onboarding and renewal windows. | `order_count >= 1`, no open High ticket, `latest_contract_end_date > as_of + 90 days`, AND `(as_of - latest_order_date) > 30 days` | `orders`, `tickets` |
| 5 | `RULE_05_CHURNED_WINBACK` | `Customer_Lapsed` | Former customer whose latest subscription has already expired. | `order_count >= 1`, no open High ticket, AND `latest_contract_end_date < as_of` | `orders`, `tickets` |
| 6 | `RULE_06_OPPORTUNITY_ENTERPRISE` | `Opportunity` | Mid-market / Enterprise prospect with an active sales deal. | `order_count == 0`, `>= 1` opp with `stage IN ('Qualification','Proposal','Negotiation')`, AND (`company_size >= 250` OR `max_open_opp_amount >= 50000`) | `leads`, `opportunities`, `orders` |
| 7 | `RULE_07_OPPORTUNITY_INSIDE` | `Opportunity` | SMB prospect with an active sales deal. | `order_count == 0`, `>= 1` opp with `stage IN ('Qualification','Proposal','Negotiation')`, below Enterprise cutoffs | `leads`, `opportunities`, `orders` |
| 8 | `RULE_08_LOST_OR_DISQUALIFIED` | `Lost` | Explicitly lost or disqualified non-customer; suppressed from outreach. | `order_count == 0`, no open opp, AND (`lead_status IN ('Lost','Disqualified')` OR `has_closed_lost_opp = TRUE`) | `leads`, `opportunities`, `orders` |
| 9 | `RULE_09_SQL_ENTERPRISE` | `SQL` | Sales-ready Enterprise lead with strong buying intent. | `order_count == 0`, no open opp, not Lost, (`lead_score >= 60` OR `lead_status = 'Qualified'`), AND `company_size >= 250` | `leads`, `activities`, `opportunities`, `orders` |
| 10 | `RULE_10_SQL_INSIDE` | `SQL` | Sales-ready SMB lead with strong buying intent. | `order_count == 0`, no open opp, not Lost, (`lead_score >= 60` OR `lead_status = 'Qualified'`), `company_size < 250` or blank | `leads`, `activities`, `opportunities`, `orders` |
| 11 | `RULE_11_DORMANT` | `Dormant` | Previously engaged non-customer gone cold (>90 days inactive). | `order_count == 0`, no open opp, not Lost/SQL, `valid_activity_count >= 1`, AND `(as_of - latest_activity_date) > 90 days` | `leads`, `activities`, `opportunities`, `orders` |
| 12 | `RULE_12_MQL` | `MQL` | Marketing-qualified lead showing warm engagement, not yet SQL. | `order_count == 0`, no open opp, not Lost/SQL/Dormant, AND `lead_score >= 20` | `leads`, `activities`, `opportunities`, `orders` |
| 13 | `RULE_13_SUBSCRIBER` | `Subscriber` | Early-stage or zero-activity clean lead awaiting nurture. | `order_count == 0`, no open opp, not Lost/SQL/Dormant/MQL, `lead_status IN ('New','Working')`, AND `lead_score < 20` | `leads`, `activities`, `opportunities`, `orders` |
| 14 | `RULE_14_NEEDS_REVIEW` | `Needs_Review` | Catch-all fallback that **always evaluates `True`** (`matched=True` in `lead_decision_trace` for every lead) and wins only if rules 01–13 all return `False` (e.g., `Converted` with zero orders after dedupe, or unexpected status). | Always `True` (lowest precedence catch-all; wins iff `RULE_01`–`RULE_13` all fail). *Note: after dedupe + child re-pointing on `2026-11-16`, `0` `Converted` leads have zero orders (`L9003`/`L9006` merge with `L0064`/`L0133`), so `Needs_Review` holds `0` leads.* | All clean tables |

### Stages Merged or Dropped (Unsupported by Raw Data)
- **Product-Qualified Lead (PQL) / Free Trial:** Dropped—there is no login, usage, or trial-expiration telemetry in any extract.
- **Expansion / Upsell Customer Sub-stage:** Merged into `Customer_Active` / `Customer_Onboarding` with an `OPEN_OPPORTUNITY` flag in `secondary_flags`—`orders.csv` lacks an `order_type` (`new`/`renewal`/`expansion`) or `plan_tier` column.
- **Disqualified vs Lost:** Merged into `Lost` (team `Suppression / Archive`) with `secondary_flags` preserving `DISQUALIFIED_STATUS` vs `CLOSED_LOST_OPP` so both are suppressed from sales queues.
- **Quarantined (`rejects`):** Unusable rows (e.g. `L8000`–`L8004` anonymous blank-email visitors, `L8500`–`L8503` invalid emails, `L7771`–`L7776` orphan children) exit into `rejects` before lifecycle routing, never dropped silently.

---

## 2. Team Ownership, Default Priority & SLA

| Stage | Owning Team | Why This Team Owns It | Default Priority | SLA |
|---|---|---|---:|---|
| `Customer_Service_Risk` | `Service` | Unresolved High-severity tickets (`Open`/`Pending`/`Escalated`) destroy trust if Sales or Renewals pitches before support resolves the outage/bug. | `P1` | `4h` |
| `Customer_Renewal_Window` | `Renewals` | Dedicated renewal specialists manage commercials, multi-year terms, and churn prevention within 90 days of expiry (elevated to `P1` when `<= 30` days). | `P2` | `24h` |
| `Customer_Onboarding` | `Customer Success (Onboarding)` | First 30 days post-purchase determine adoption; CS owns kickoff and setup without competing commercial noise. | `P2` | `24h` |
| `Customer_Active` | `Account Management` | Healthy post-onboarding accounts need periodic QBRs and relationship stewardship. | `P3` | `72h` |
| `Customer_Lapsed` | `Win-back` | Expired subscriptions require targeted win-back offers and churn diagnostics rather than standard renewal reminders. | `P2` | `48h` |
| `Opportunity` (Enterprise) | `Enterprise Sales` | High-ACV / large-org deals (`>= 250` employees or `>= $50,000`) require dedicated AE discovery and custom contracting. | `P1` | `4h` |
| `Opportunity` (Inside) | `Inside Sales` | High-velocity SMB deals (`< 250` employees) convert fastest via inside reps. | `P2` | `24h` |
| `Lost` | `Suppression / Archive` | Explicitly lost or disqualified leads must be suppressed so reps do not burn call capacity or annoy opt-outs. | `P4` | `None` |
| `SQL` (Enterprise) | `Enterprise Sales` | Enterprise leads crossing `sql_threshold` (`60`) or `Qualified` status need fast AE outreach while intent is hot. | `P1` | `4h` |
| `SQL` (Inside) | `Inside Sales` | SMB SQLs need rapid inside-sales qualification calls within 24 hours. | `P2` | `24h` |
| `Dormant` | `Reactivation` | Leads silent `> 90` days need re-engagement campaigns rather than live rep dialing. | `P3` | `72h` |
| `MQL` | `Inside Sales` | Warm engaged leads (`score 20–59`) receive structured follow-up sequences to book discovery. | `P2` | `24h` |
| `Subscriber` | `Marketing Nurture` | Unengaged or early-stage leads (`score < 20`) belong in automated education drips until intent rises. | `P4` | `7d` |
| `Needs_Review` | `RevOps / Manual Review` | Edge cases with contradictory signals (e.g., `Converted` with zero orders) require human data audit. | `P3` | `48h` |

---

## 3. Precedence Rules & Multi-Qualification (`secondary_flags`)

Evaluation runs strictly top-to-bottom (`RULE_01` → `RULE_14`). **First match wins** so every clean lead receives exactly one `stage` and one `team`. All other conditions the lead also satisfies are recorded in `secondary_flags` (e.g., `["RENEWAL_WINDOW_30D", "LAPSED_PRIOR_ORDER"]`), giving downstream teams full context without double-queuing.

### Customer-With-Open-Opportunity Routing Choice (`Account Management` / `Onboarding` over `Sales`)
When an active paying customer (`order_count >= 1`, `latest_contract_end_date > as_of + 90 days`) also has an open expansion/upsell opportunity (`stage IN ('Qualification','Proposal','Negotiation')`), `RULE_03_ONBOARDING` and `RULE_04_ACTIVE_CUSTOMER` take precedence over `RULE_06`/`RULE_07` (`Opportunity`). **Why:** existing customers already have an assigned post-sale relationship owner (`Customer Success (Onboarding)` during the first 30 days or `Account Management` thereafter). Routing them into new-business `Inside Sales` or `Enterprise Sales` queues creates uncoordinated outreach during onboarding or steady-state stewardship. Instead, the account stays with `Account Management` (or `Onboarding`) and carries `OPEN_OPPORTUNITY` in `secondary_flags` so the Account Manager coordinates the expansion internally.

### Justification for Every Adjacent Pair
1. **`RULE_01_SERVICE_ESCALATION` > `RULE_02_RENEWAL_WINDOW`:** Sending a renewal quote while a `High`-severity ticket is `Open`/`Escalated` (observed on `L0123`, `L0139`, `L0175`) causes churn; Service resolves the blocker first, while `RENEWAL_DUE_90D` is attached in `secondary_flags`.
2. **`RULE_02_RENEWAL_WINDOW` > `RULE_03_ONBOARDING`:** If a short-term contract were bought within 30 days and already expires within 90 days, preventing imminent lapse outweighs onboarding check-ins.
3. **`RULE_03_ONBOARDING` > `RULE_04_ACTIVE_CUSTOMER`:** Customers inside their first 30 days need structured Onboarding rather than passive Account Management.
4. **`RULE_04_ACTIVE_CUSTOMER` > `RULE_05_CHURNED_WINBACK`:** Customers with an active future contract (`> 90` days) who also had a past expired order (`L0058`, `L0103`, `L0148`, `L0218`) are retained accounts, not lapsed.
5. **`RULE_05_CHURNED_WINBACK` > `RULE_06_OPPORTUNITY_ENTERPRISE`:** A former paying customer whose contract lapsed needs Win-back history and churn context rather than being treated as a net-new prospect; any open opp is preserved in `secondary_flags`.
6. **`RULE_06_OPPORTUNITY_ENTERPRISE` > `RULE_07_OPPORTUNITY_INSIDE`:** Larger organizations (`>= 250` employees or `>= $50,000` deal) require Enterprise AE routing before falling back to Inside Sales.
7. **`RULE_07_OPPORTUNITY_INSIDE` > `RULE_08_LOST_OR_DISQUALIFIED`:** An active open opportunity overrides a stale `Lost` lead status (e.g., re-opened deal), while `PRIOR_LOST_STATUS` is flagged.
8. **`RULE_08_LOST_OR_DISQUALIFIED` > `RULE_09_SQL_ENTERPRISE`:** Explicitly `Lost`/`Disqualified` leads must stay suppressed even if old historical activities yield a high score.
9. **`RULE_09_SQL_ENTERPRISE` > `RULE_10_SQL_INSIDE`:** Enterprise SQLs route to `Enterprise Sales` before defaulting SMB/unknown-size SQLs to `Inside Sales`.
10. **`RULE_10_SQL_INSIDE` > `RULE_11_DORMANT`:** Any lead explicitly marked `Qualified` or still scoring `>= 60` after recency decay warrants Sales attention before being archived to `Reactivation`.
11. **`RULE_11_DORMANT` > `RULE_12_MQL`:** A non-SQL lead whose last touchpoint is `> 90` days old is stale (`Dormant`) even if old cumulative points exceed `20`; `STALE_MQL_SCORE` is noted in `secondary_flags`.
12. **`RULE_12_MQL` > `RULE_13_SUBSCRIBER`:** Recent warm engagement (`score >= 20`) graduates a lead out of passive Marketing Nurture into Inside Sales follow-up.
13. **`RULE_13_SUBSCRIBER` > `RULE_14_NEEDS_REVIEW`:** Standard `New`/`Working` low-score leads go to Marketing Nurture; only genuine rule anomalies fall through to `Needs_Review`.

---

## 4. Reason Text Template

Every routed lead stores a deterministic, human-readable `reason` citing the winning rule's real facts and any high-priority suppressed signal:

- **Service Risk:** `"Open {severity}-severity ticket {ticket_id} ({status}, {ticket_age_days} days old) outranks {suppressed_context}."`
  *(Example: `"Open High-severity ticket T00053 (Escalated, 5 days old) outranks renewal due in 29 days."`)*
- **Renewal Window:** `"Latest contract {order_id} ends on {contract_end_date} ({days_to_renewal} days from {as_of_date}); CLV ${clv_usd:,.0f}."`
- **Opportunity / SQL:** `"{stage} via {trigger_fact} (score {score}/100, company_size={company_size}); routed to {team}."`
- **Dormant / Subscriber / Lost:** `"{stage}: {primary_fact} (last activity {days_since_last_activity}d ago, score {score}/100)."`

---

## 5. Key Assumptions & Business Questions

| # | Assumption | Why | Question for Business | Impact if Wrong |
|---|---|---|---|---|
| 1 | **`renewal_window_days = 90`** (with `<= 30` days elevated to `P1`) | Standard SaaS B2B quarterly renewal horizon; matches `12` customers in raw `orders.csv`. | Is 90 days the right outreach window for Renewals, or should Enterprise contracts start at 120 days and SMB at 60 days? | Too short leaves insufficient procurement time; too long floods Renewals with premature renewals. |
| 2 | **`onboarding_days = 30`** | `16` customers ordered within 30 days of `2026-11-16` (and `0` additional between 31–60 days). | Does Customer Success hand off accounts to Account Management after 30 days, or after a longer 60/90-day implementation? | Customers who are still implementing past day 30 move to Account Management early. |
| 3 | **`dormant_after_days = 90`** | `90%` of valid activities occurred within `89` days of `2026-11-16`; `11` non-opp leads sit beyond 90 days. | After how many days of inactivity should a non-customer move from Nurture/MQL into Reactivation? | Wrong cutoff either premature-archives active buyers or wastes rep time on cold leads. |
| 4 | **`enterprise_cutoff = 250` employees** (fallback `>= $50,000` deal/order) | `company_size` has discrete tiers splitting nearly 50/50 at `250`, and `orders.amount` jumps cleanly from `$24,000` to `$60,000`. | What employee headcount or ACV threshold defines Enterprise Sales vs Inside Sales? | Misroutes high-value deals to SMB reps or overloads Enterprise AEs with small deals. |
| 5 | **"Open" High-severity ticket (`status IN ('Open','Pending','Escalated')` & `severity = 'High'`) triggers Service** | Directly addresses "customers with escalated tickets get sales emails" while ensuring `Low`/`Medium` pending tickets do not block Renewals or Win-back (`secondary_flags` still alerts them). | Should `Pending` or `Medium`-severity tickets also pause Renewals/Win-back, or only `Open`/`Escalated` + `High`? | Too broad stalls renewals on minor questions; too narrow lets unhappy Medium-ticket customers get sales pitches. |
| 6 | **Lifetime Value (CLV) = `SUM(orders.amount)` in USD** across all non-rejected orders per deduplicated lead | `orders.csv` has `$` amounts and no currency column; multi-order customers (`L0058`, etc.) show recurring annual orders. | Should "CLV in the renewal window" sum all historical orders for those customers or use only their current active contract's ACV? | Historical sum slightly inflates active recurring revenue for multi-year customers. |
| 7 | **`leads.created_date` is treated as CRM import date, not first-touch date** | `52.94%` of orders (`36/68`) and `33.33%` of opps (`33/99`) have earlier dates than `leads.created_date`. | Was `leads.csv` migrated/re-created after historical orders? Should we keep those child rows rather than rejecting them? | Rejecting `event < created_date` would erase over half of closed revenue. |

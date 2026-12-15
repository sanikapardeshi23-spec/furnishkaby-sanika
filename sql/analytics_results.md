# Part C Analytics Results

Generated from `crm.duckdb` running `sql/analytics.sql`.

## Q1: How many leads sit in each lifecycle stage?

```sql
-- =============================================================================
-- Part C Analytics Queries (DuckDB)
-- Definitions match sql/analytics_plan.md and config/rules.yaml
-- Reference date: 2026-11-16 | Rules version: v1.0
-- =============================================================================
-- Q1: How many leads sit in each lifecycle stage?
-- Definition: Count and percentage share of clean, deduplicated leads per stage
--   in lead_lifecycle for as_of_date = 2026-11-16 and rules_version = v1.0.
-- Assumptions: Quarantined leads (9 rows) are tracked in rejects separately so
--   clean stage shares sum to 100% of routed leads (240). Ties broken by stage ASC.
```

| stage | lead_count | share_pct |
| --- | --- | --- |
| Subscriber | 70 | 29.17 |
| SQL | 54 | 22.5 |
| Opportunity | 23 | 9.58 |
| Lost | 18 | 7.5 |
| Customer_Active | 16 | 6.67 |
| Customer_Lapsed | 15 | 6.25 |
| Customer_Onboarding | 15 | 6.25 |
| Dormant | 10 | 4.17 |
| Customer_Renewal_Window | 9 | 3.75 |
| Customer_Service_Risk | 7 | 2.92 |
| MQL | 3 | 1.25 |

## Q2: What is the workload (lead count) per team and priority?

```sql
-- Q2: What is the workload (lead count) per team and priority?
-- Definition: Lead count and average composite priority_score grouped by
--   (team, priority) in lead_lifecycle for 2026-11-16 / v1.0.
-- Assumptions: Includes every routed team with >=1 lead; deterministic sort by
--   team ASC, priority ASC (P1..P4). Zero-lead teams appear as empty queue CSVs.
```

| team | priority | lead_count | avg_priority_score |
| --- | --- | --- | --- |
| Account Management | P3 | 16 | 41.52 |
| Customer Success (Onboarding) | P2 | 15 | 54.83 |
| Enterprise Sales | P1 | 37 | 75.88 |
| Inside Sales | P2 | 43 | 56.45 |
| Marketing Nurture | P4 | 70 | 22.19 |
| Reactivation | P3 | 10 | 30.9 |
| Renewals | P1 | 5 | 56.26 |
| Renewals | P2 | 4 | 57.13 |
| Service | P1 | 7 | 62.3 |
| Suppression / Archive | P4 | 18 | 19.77 |
| Win-back | P2 | 15 | 49.18 |

## Q3: How much customer lifetime value is in the renewal window?

```sql
-- Q3: How much customer lifetime value is in the renewal window?
-- Definition: Customers (>=1 clean order) whose MAX(contract_end_date) falls
--   between 2026-11-16 and 2026-11-16 + 90 days (2027-02-14 inclusive).
--   CLV = SUM(amount_usd) across all historical orders per qualifying customer.
-- Assumptions: Reports breakdown by current routed team (Renewals vs Service,
--   since Service holds customers with open High-severity tickets) plus a TOTAL row.
```

| routed_team | customer_count | total_clv_usd | active_acv_usd |
| --- | --- | --- | --- |
| TOTAL_RENEWAL_WINDOW | 12 | 423000.0 | 423000.0 |
| Renewals | 9 | 298000.0 | 298000.0 |
| Service | 3 | 125000.0 | 125000.0 |

## Q4: Which lead source produces the best share of SQL-or-better leads?

```sql
-- Q4: Which lead source produces the best share of SQL-or-better leads?
-- Definition: Share = COUNT(SQL-or-better leads) / COUNT(total clean leads) per
--   clean_leads.source, where SQL-or-better includes SQL, Opportunity, and all
--   Customer_* stages (excludes Subscriber, MQL, Dormant, Lost, Needs_Review).
-- Assumptions: Minimum-volume caveat requires total_leads >= 10 (from rules.yaml)
--   to qualify as statistically reliable for ranking "best share".
```

| source | total_leads | sql_or_better_leads | sql_or_better_share_pct | meets_min_volume_10 |
| --- | --- | --- | --- | --- |
| Paid Search | 34 | 23.0 | 67.65 | True |
| Trade Show | 30 | 20.0 | 66.67 | True |
| Referral | 34 | 20.0 | 58.82 | True |
| Website | 40 | 23.0 | 57.5 | True |
| Webinar | 34 | 19.0 | 55.88 | True |
| Partner | 36 | 19.0 | 52.78 | True |
| Outbound | 32 | 15.0 | 46.88 | True |

## Q5: Which customers have a high-severity OPEN ticket, ranked by value?

```sql
-- Q5: Which customers have a high-severity OPEN ticket, ranked by value?
-- Definition: Customers (>=1 clean order) with >=1 ticket in clean_tickets
--   where status IN ('Open', 'Pending', 'Escalated') AND severity = 'High'.
--   Ranked descending by total CLV (SUM of clean_orders.amount_usd).
-- Assumptions: Orders and tickets are pre-aggregated in separate CTEs before
--   joining to prevent multiplicative CLV inflation; orphan ticket L7773 is
--   excluded (quarantined in rejects). Ties broken by lead_id ASC.
```

| lead_id | customer_name | company | clv_usd | latest_contract_end_date | open_high_ticket_count | tickets |
| --- | --- | --- | --- | --- | --- | --- |
| L0118 | Isha Kapoor | Pioneer Finance 91 | 120000.0 | 2027-11-10 00:00:00 | 1 | T00042 (Open) |
| L0139 | Emma Singh | Apex Foods 36 | 60000.0 | 2026-12-15 00:00:00 | 1 | T00053 (Escalated) |
| L0175 | Nina Mehta | Summit Labs 79 | 60000.0 | 2026-11-28 00:00:00 | 1 | T00065 (Open) |
| L0228 | Hana Khan | Apex Health 48 | 24000.0 | 2026-08-03 00:00:00 | 1 | T00079 (Escalated) |
| L9006 | Rohan Brown | Cedar Studio 72 | 12000.0 | 2026-09-07 00:00:00 | 1 | T00049 (Escalated) |
| L0037 | Kabir Roy | Pioneer Logistics 58 | 5000.0 | 2026-02-21 00:00:00 | 1 | T00017 (Open) |
| L0123 | Dev Patel | North Finance 65 | 5000.0 | 2026-12-21 00:00:00 | 1 | T00044 (Open) |

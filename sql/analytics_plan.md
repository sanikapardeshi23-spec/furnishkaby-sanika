# Part C Analytics Plan (`sql/analytics_plan.md`)

Exact metric definitions and source tables/columns for the five Part C SQL queries against DuckDB ([sql/schema.sql](schema.sql)). All queries filter `as_of_date = DATE '2026-11-16'` and `rules_version = 'v1.0'`.

---

## Q1. How many leads sit in each lifecycle stage?
- **Definition:** Count (and `%` share) of clean, deduplicated leads per `stage` in `lead_lifecycle`. Also report quarantined lead count from `rejects` (`source_file = 'leads.csv'`) separately for full reconciliation (`259` raw → `9` quarantined + `10` merged + `240` routed).
- **Tables & Columns:** `lead_lifecycle (stage, lead_id, as_of_date, rules_version)`, `rejects (source_file, reason_code, as_of_date)`.

## Q2. What is the workload (lead count) per team and priority?
- **Definition:** Count of clean leads grouped by `(team, priority)` in `lead_lifecycle`, plus total leads per `team` and average `priority_score`, ordered by `team` and `priority` (`P1` → `P4`).
- **Tables & Columns:** `lead_lifecycle (team, priority, priority_score, lead_id, as_of_date, rules_version)`.

## Q3. How much customer lifetime value is in the renewal window?
- **Definition:**
  - **Renewal window:** Customers (`>= 1` row in `clean_orders`) whose `MAX(contract_end_date)` sits between `as_of_date` and `as_of_date + INTERVAL '90 days'` (`2026-11-16` through `2027-02-14`).
  - **Customer Lifetime Value (CLV):** `SUM(clean_orders.amount_usd)` across **all** historical orders for those qualifying customers (noting in results both **all customers in the 90-day renewal window** [`12` customers, including the `3` temporarily held by `Service`] and **net Renewals-routed customers** [`8`–`9` customers], plus active ACV vs cumulative historical CLV).
- **Tables & Columns:** `clean_orders (lead_id, amount_usd, contract_end_date, as_of_date)`, `lead_lifecycle (lead_id, stage, team, as_of_date, rules_version)`.

## Q4. Which lead source produces the best share of SQL-or-better leads?
- **Definition:**
  - **SQL-or-better stages:** `stage IN ('SQL', 'Opportunity', 'Customer_Onboarding', 'Customer_Active', 'Customer_Renewal_Window', 'Customer_Service_Risk', 'Customer_Lapsed')` (excludes `Subscriber`, `MQL`, `Dormant`, `Lost`, `Needs_Review`).
  - **Best share:** `COUNT(SQL-or-better leads) / COUNT(total clean leads)` per `clean_leads.source`, expressed as a percentage.
  - **Minimum-volume caveat:** Filter/annotate sources against `min_source_volume_for_analytics = 10` (`rules.yaml`) so tiny/unknown sources cannot skew rankings (in raw data all 7 sources have `34–48` leads, so all clear `>= 10`).
- **Tables & Columns:** `clean_leads (lead_id, source, as_of_date)`, `lead_lifecycle (lead_id, stage, as_of_date, rules_version)`.

## Q5. Which customers have a high-severity open ticket, ranked by value?
- **Definition:**
  - **Customer:** `>= 1` row in `clean_orders`.
  - **High-severity open ticket:** `>= 1` row in `clean_tickets` with `status IN ('Open', 'Pending', 'Escalated')` AND `severity = 'High'`.
  - **Ranked by value:** Ranked descending by total `clv_usd = SUM(clean_orders.amount_usd)` (with `latest_contract_end_date` and open ticket details shown, plus deterministic tie-break `lead_id ASC`). Also note orphan open High-severity ticket `T00082` (`L7773`) in `rejects` separately.
- **Tables & Columns:** `clean_leads (lead_id, first_name, last_name, company, as_of_date)`, `clean_orders (lead_id, amount_usd, contract_end_date, as_of_date)`, `clean_tickets (lead_id, ticket_id, status, severity, opened_date, as_of_date)`.

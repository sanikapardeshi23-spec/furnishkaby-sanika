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
WITH scoped AS (
    SELECT stage
    FROM lead_lifecycle
    WHERE as_of_date = DATE '2026-11-16'
      AND rules_version = 'v1.0'
),
tot AS (
    SELECT COUNT(*) AS total_leads FROM scoped
)
SELECT
    s.stage,
    COUNT(*) AS lead_count,
    ROUND(100.0 * COUNT(*) / NULLIF(t.total_leads, 0), 2) AS share_pct
FROM scoped s
CROSS JOIN tot t
GROUP BY s.stage, t.total_leads
ORDER BY lead_count DESC, s.stage ASC;

-- Q2: What is the workload (lead count) per team and priority?
-- Definition: Lead count and average composite priority_score grouped by
--   (team, priority) in lead_lifecycle for 2026-11-16 / v1.0.
-- Assumptions: Includes every routed team with >=1 lead; deterministic sort by
--   team ASC, priority ASC (P1..P4). Zero-lead teams appear as empty queue CSVs.
SELECT
    team,
    priority,
    COUNT(*) AS lead_count,
    ROUND(COALESCE(AVG(priority_score), 0.0), 2) AS avg_priority_score
FROM lead_lifecycle
WHERE as_of_date = DATE '2026-11-16'
  AND rules_version = 'v1.0'
GROUP BY team, priority
ORDER BY team ASC, priority ASC;

-- Q3: How much customer lifetime value is in the renewal window?
-- Definition: Customers (>=1 clean order) whose MAX(contract_end_date) falls
--   between 2026-11-16 and 2026-11-16 + 90 days (2027-02-14 inclusive).
--   CLV = SUM(amount_usd) across all historical orders per qualifying customer.
-- Assumptions: Reports breakdown by current routed team (Renewals vs Service,
--   since Service holds customers with open High-severity tickets) plus a TOTAL row.
WITH customer_orders AS (
    SELECT
        lead_id,
        SUM(amount_usd) AS clv_usd,
        MAX(contract_end_date) AS latest_contract_end_date,
        ARG_MAX(amount_usd, contract_end_date) AS latest_contract_acv_usd
    FROM clean_orders
    WHERE as_of_date = DATE '2026-11-16'
    GROUP BY lead_id
),
renewal_cohort AS (
    SELECT
        co.lead_id,
        co.clv_usd,
        co.latest_contract_acv_usd,
        co.latest_contract_end_date,
        COALESCE(ll.team, 'Unrouted') AS routed_team
    FROM customer_orders co
    LEFT JOIN lead_lifecycle ll
      ON co.lead_id = ll.lead_id
     AND ll.as_of_date = DATE '2026-11-16'
     AND ll.rules_version = 'v1.0'
    WHERE co.latest_contract_end_date BETWEEN DATE '2026-11-16' AND DATE '2026-11-16' + INTERVAL '90 days'
)
SELECT
    routed_team,
    COUNT(*) AS customer_count,
    ROUND(COALESCE(SUM(clv_usd), 0.0), 2) AS total_clv_usd,
    ROUND(COALESCE(SUM(latest_contract_acv_usd), 0.0), 2) AS active_acv_usd
FROM renewal_cohort
GROUP BY routed_team
UNION ALL
SELECT
    'TOTAL_RENEWAL_WINDOW' AS routed_team,
    COUNT(*) AS customer_count,
    ROUND(COALESCE(SUM(clv_usd), 0.0), 2) AS total_clv_usd,
    ROUND(COALESCE(SUM(latest_contract_acv_usd), 0.0), 2) AS active_acv_usd
FROM renewal_cohort
ORDER BY customer_count DESC, routed_team ASC;

-- Q4: Which lead source produces the best share of SQL-or-better leads?
-- Definition: Share = COUNT(SQL-or-better leads) / COUNT(total clean leads) per
--   clean_leads.source, where SQL-or-better includes SQL, Opportunity, and all
--   Customer_* stages (excludes Subscriber, MQL, Dormant, Lost, Needs_Review).
-- Assumptions: Minimum-volume caveat requires total_leads >= 10 (from rules.yaml)
--   to qualify as statistically reliable for ranking "best share".
WITH joined AS (
    SELECT
        COALESCE(cl.source, 'Unknown') AS source,
        ll.stage,
        CASE
            WHEN ll.stage IN (
                'SQL',
                'Opportunity',
                'Customer_Onboarding',
                'Customer_Active',
                'Customer_Renewal_Window',
                'Customer_Service_Risk',
                'Customer_Lapsed'
            ) THEN 1
            ELSE 0
        END AS is_sql_or_better
    FROM clean_leads cl
    INNER JOIN lead_lifecycle ll
      ON cl.lead_id = ll.lead_id
     AND cl.as_of_date = ll.as_of_date
    WHERE cl.as_of_date = DATE '2026-11-16'
      AND ll.rules_version = 'v1.0'
)
SELECT
    source,
    COUNT(*) AS total_leads,
    SUM(is_sql_or_better) AS sql_or_better_leads,
    ROUND(100.0 * SUM(is_sql_or_better) / NULLIF(COUNT(*), 0), 2) AS sql_or_better_share_pct,
    (COUNT(*) >= 10) AS meets_min_volume_10
FROM joined
GROUP BY source
ORDER BY meets_min_volume_10 DESC, sql_or_better_share_pct DESC, total_leads DESC, source ASC;

-- Q5: Which customers have a high-severity OPEN ticket, ranked by value?
-- Definition: Customers (>=1 clean order) with >=1 ticket in clean_tickets
--   where status IN ('Open', 'Pending', 'Escalated') AND severity = 'High'.
--   Ranked descending by total CLV (SUM of clean_orders.amount_usd).
-- Assumptions: Orders and tickets are pre-aggregated in separate CTEs before
--   joining to prevent multiplicative CLV inflation; orphan ticket L7773 is
--   excluded (quarantined in rejects). Ties broken by lead_id ASC.
WITH orders_agg AS (
    SELECT
        lead_id,
        SUM(amount_usd) AS clv_usd,
        MAX(contract_end_date) AS latest_contract_end_date
    FROM clean_orders
    WHERE as_of_date = DATE '2026-11-16'
    GROUP BY lead_id
),
open_high_tickets AS (
    SELECT
        lead_id,
        COUNT(*) AS open_high_ticket_count,
        STRING_AGG(ticket_id || ' (' || status || ')', ', ' ORDER BY opened_date DESC, ticket_id ASC) AS tickets
    FROM clean_tickets
    WHERE as_of_date = DATE '2026-11-16'
      AND status IN ('Open', 'Pending', 'Escalated')
      AND severity = 'High'
    GROUP BY lead_id
)
SELECT
    o.lead_id,
    TRIM(COALESCE(cl.first_name, '') || ' ' || COALESCE(cl.last_name, '')) AS customer_name,
    COALESCE(cl.company, '') AS company,
    ROUND(o.clv_usd, 2) AS clv_usd,
    o.latest_contract_end_date,
    t.open_high_ticket_count,
    t.tickets
FROM orders_agg o
INNER JOIN open_high_tickets t
  ON o.lead_id = t.lead_id
INNER JOIN clean_leads cl
  ON o.lead_id = cl.lead_id
 AND cl.as_of_date = DATE '2026-11-16'
ORDER BY o.clv_usd DESC, o.lead_id ASC;

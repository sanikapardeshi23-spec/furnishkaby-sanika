-- =============================================================================
-- CRM Lifecycle ETL Warehouse Schema (DuckDB)
-- =============================================================================
-- Idempotency Strategy:
--   1. Staging (`stg_*`) and current-state clean/map tables (`clean_*`,
--      `lead_id_map`) are truncated/replaced or keyed by `as_of_date` during a run
--      so repeated runs for the same `--as-of` date never duplicate rows.
--   2. Versioned/dated analytical tables (`lead_score`, `lead_lifecycle`,
--      `lead_decision_trace`, `lead_lifecycle_snapshot`, `rejects`, `run_health`)
--      use DELETE-THEN-INSERT scoped to `(as_of_date, rules_version)` (or
--      `as_of_date`), wrapped inside a single DuckDB transaction. Re-running with
--      identical inputs and `--as-of` produces byte-identical row sets while
--      preserving other `as_of_date` snapshots and other `rules_version` runs.
--   3. `rule_change_impact` uses DELETE-THEN-INSERT scoped to
--      `(as_of_date, from_version, to_version)`.
--   4. `run_log.started_at` is strictly an operational audit field and NEVER
--      influences cleaning, scoring, routing, ranking, or analytics results.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Staging Tables (raw strings preserved 1:1 from CSVs)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg_leads (
    lead_id       VARCHAR NOT NULL,
    first_name    VARCHAR,
    last_name     VARCHAR,
    email         VARCHAR,
    phone         VARCHAR,
    company       VARCHAR,
    company_size  VARCHAR,
    industry      VARCHAR,
    country       VARCHAR,
    source        VARCHAR,
    lead_status   VARCHAR,
    created_date  VARCHAR,
    owner         VARCHAR,
    as_of_date    DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS stg_activities (
    activity_id    VARCHAR NOT NULL,
    lead_id        VARCHAR,
    activity_type  VARCHAR,
    activity_date  VARCHAR,
    as_of_date     DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS stg_opportunities (
    opp_id      VARCHAR NOT NULL,
    lead_id     VARCHAR,
    stage       VARCHAR,
    amount      VARCHAR,
    close_date  VARCHAR,
    as_of_date  DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS stg_orders (
    order_id           VARCHAR NOT NULL,
    lead_id            VARCHAR,
    order_date         VARCHAR,
    amount             VARCHAR,
    contract_end_date  VARCHAR,
    as_of_date         DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS stg_tickets (
    ticket_id    VARCHAR NOT NULL,
    lead_id      VARCHAR,
    opened_date  VARCHAR,
    status       VARCHAR,
    severity     VARCHAR,
    as_of_date   DATE NOT NULL
);

-- -----------------------------------------------------------------------------
-- 2. Deduplication Map & Clean Relational Tables
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lead_id_map (
    raw_lead_id       VARCHAR NOT NULL,
    survivor_lead_id  VARCHAR NOT NULL,
    match_key         VARCHAR NOT NULL, -- 'email', 'phone', or 'self'
    is_survivor       BOOLEAN NOT NULL,
    has_conflict      BOOLEAN NOT NULL,
    as_of_date        DATE NOT NULL,
    PRIMARY KEY (as_of_date, raw_lead_id)
);

CREATE TABLE IF NOT EXISTS clean_leads (
    lead_id          VARCHAR NOT NULL, -- canonical survivor_lead_id
    first_name       VARCHAR,
    last_name        VARCHAR,
    email            VARCHAR NOT NULL,
    phone            VARCHAR,          -- E.164 or NULL
    company          VARCHAR,
    company_size     INTEGER,          -- NULL when missing
    industry         VARCHAR,
    country          VARCHAR,          -- canonical name (India, USA, UK, Germany, UAE)
    source           VARCHAR,
    lead_status      VARCHAR NOT NULL, -- canonical Title Case
    created_date     DATE NOT NULL,
    first_seen_date  DATE NOT NULL,    -- MIN(created_date) across duplicate cluster
    owner            VARCHAR NOT NULL, -- rep id or 'Unassigned'
    dq_flags         VARCHAR NOT NULL, -- JSON array of DQ flag codes
    trust_score      INTEGER NOT NULL, -- 0..100
    trust_breakdown  VARCHAR NOT NULL, -- JSON object/list of applied penalties
    as_of_date       DATE NOT NULL,
    PRIMARY KEY (as_of_date, lead_id)
);

CREATE TABLE IF NOT EXISTS clean_activities (
    activity_id    VARCHAR NOT NULL,
    lead_id        VARCHAR NOT NULL, -- mapped to survivor_lead_id
    raw_lead_id    VARCHAR NOT NULL,
    activity_type  VARCHAR NOT NULL,
    activity_date  DATE NOT NULL,
    dq_flags       VARCHAR NOT NULL,
    as_of_date     DATE NOT NULL,
    PRIMARY KEY (as_of_date, activity_id)
);

CREATE TABLE IF NOT EXISTS clean_opportunities (
    opp_id       VARCHAR NOT NULL,
    lead_id      VARCHAR NOT NULL,   -- mapped to survivor_lead_id
    raw_lead_id  VARCHAR NOT NULL,
    stage        VARCHAR NOT NULL,
    amount_usd   DOUBLE NOT NULL,
    close_date   DATE NOT NULL,
    dq_flags     VARCHAR NOT NULL,
    as_of_date   DATE NOT NULL,
    PRIMARY KEY (as_of_date, opp_id)
);

CREATE TABLE IF NOT EXISTS clean_orders (
    order_id           VARCHAR NOT NULL,
    lead_id            VARCHAR NOT NULL, -- mapped to survivor_lead_id
    raw_lead_id        VARCHAR NOT NULL,
    order_date         DATE NOT NULL,
    amount_usd         DOUBLE NOT NULL,
    contract_end_date  DATE NOT NULL,
    dq_flags           VARCHAR NOT NULL,
    as_of_date         DATE NOT NULL,
    PRIMARY KEY (as_of_date, order_id)
);

CREATE TABLE IF NOT EXISTS clean_tickets (
    ticket_id    VARCHAR NOT NULL,
    lead_id      VARCHAR NOT NULL,   -- mapped to survivor_lead_id
    raw_lead_id  VARCHAR NOT NULL,
    opened_date  DATE NOT NULL,
    status       VARCHAR NOT NULL,
    severity     VARCHAR NOT NULL,
    dq_flags     VARCHAR NOT NULL,
    as_of_date   DATE NOT NULL,
    PRIMARY KEY (as_of_date, ticket_id)
);

-- -----------------------------------------------------------------------------
-- 3. Scoring, Lifecycle Classification, Trace & Snapshots
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lead_score (
    lead_id               VARCHAR NOT NULL,
    as_of_date            DATE NOT NULL,
    rules_version         VARCHAR NOT NULL,
    score                 INTEGER NOT NULL, -- 0..100
    activity_count        INTEGER NOT NULL,
    last_activity_date    DATE,
    score_breakdown_json  VARCHAR NOT NULL,
    PRIMARY KEY (as_of_date, rules_version, lead_id)
);

CREATE TABLE IF NOT EXISTS lead_lifecycle (
    lead_id          VARCHAR NOT NULL,
    stage            VARCHAR NOT NULL,
    team             VARCHAR NOT NULL,
    priority         VARCHAR NOT NULL,      -- P1..P4
    score            INTEGER NOT NULL,      -- 0..100
    priority_score   DOUBLE NOT NULL,       -- 0..100 composite queue score
    queue_rank       INTEGER NOT NULL,      -- 1..N deterministic rank within team
    trust_score      INTEGER NOT NULL,      -- 0..100
    rule_id          VARCHAR NOT NULL,      -- winning rule_id
    reason           VARCHAR NOT NULL,
    why_not          VARCHAR,               -- closest higher-precedence rule missed
    next_step        VARCHAR,               -- derived strictly from decision trace facts
    secondary_flags  VARCHAR NOT NULL,      -- JSON array of other matched stage flags
    rules_version    VARCHAR NOT NULL,
    as_of_date       DATE NOT NULL,
    PRIMARY KEY (as_of_date, rules_version, lead_id)
);

ALTER TABLE lead_lifecycle ADD COLUMN IF NOT EXISTS next_step VARCHAR;

CREATE TABLE IF NOT EXISTS lead_decision_trace (
    lead_id        VARCHAR NOT NULL,
    as_of_date     DATE NOT NULL,
    rules_version  VARCHAR NOT NULL,
    rule_id        VARCHAR NOT NULL,
    rule_order     INTEGER NOT NULL,
    evaluated      BOOLEAN NOT NULL,
    matched        BOOLEAN NOT NULL,
    facts_json     VARCHAR NOT NULL,
    PRIMARY KEY (as_of_date, rules_version, lead_id, rule_id)
);

CREATE TABLE IF NOT EXISTS lead_lifecycle_snapshot (
    as_of_date     DATE NOT NULL,
    lead_id        VARCHAR NOT NULL,
    stage          VARCHAR NOT NULL,
    team           VARCHAR NOT NULL,
    rules_version  VARCHAR NOT NULL,
    PRIMARY KEY (as_of_date, rules_version, lead_id)
);

CREATE TABLE IF NOT EXISTS rule_change_impact (
    as_of_date    DATE NOT NULL,
    from_version  VARCHAR NOT NULL,
    to_version    VARCHAR NOT NULL,
    lead_id       VARCHAR NOT NULL,
    old_stage     VARCHAR NOT NULL,
    new_stage     VARCHAR NOT NULL,
    old_team      VARCHAR NOT NULL,
    new_team      VARCHAR NOT NULL,
    PRIMARY KEY (as_of_date, from_version, to_version, lead_id)
);

-- -----------------------------------------------------------------------------
-- 4. Quarantine, Operational Run Log & Health Drift
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS rejects (
    source_file    VARCHAR NOT NULL,
    source_row_id  VARCHAR NOT NULL,
    reason_code    VARCHAR NOT NULL,
    reason_text    VARCHAR NOT NULL,
    raw_record     VARCHAR NOT NULL, -- JSON representation of original row
    as_of_date     DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS run_log (
    run_id         VARCHAR NOT NULL,
    as_of_date     DATE NOT NULL,
    stage_name     VARCHAR NOT NULL,
    rows_in        INTEGER NOT NULL,
    rows_out       INTEGER NOT NULL,
    rows_rejected  INTEGER NOT NULL,
    started_at     TIMESTAMP NOT NULL, -- operational log only; never affects outputs
    status         VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS run_health (
    as_of_date      DATE NOT NULL,
    metric          VARCHAR NOT NULL,
    value           DOUBLE NOT NULL,
    previous_value  DOUBLE,
    drift_pct       DOUBLE,
    flag            VARCHAR NOT NULL, -- 'OK', 'NO_BASELINE', or 'WARN'
    PRIMARY KEY (as_of_date, metric)
);

CREATE OR REPLACE VIEW stage_transitions AS
WITH ordered AS (
    SELECT
        lead_id,
        as_of_date,
        rules_version,
        stage,
        LAG(stage) OVER (PARTITION BY lead_id, rules_version ORDER BY as_of_date) AS from_stage,
        LAG(as_of_date) OVER (PARTITION BY lead_id, rules_version ORDER BY as_of_date) AS from_date
    FROM lead_lifecycle_snapshot
)
SELECT
    from_date,
    as_of_date AS to_date,
    rules_version,
    from_stage,
    stage AS to_stage,
    COUNT(*) AS lead_count
FROM ordered
WHERE from_stage IS NOT NULL
GROUP BY from_date, as_of_date, rules_version, from_stage, stage
ORDER BY from_date, to_date, lead_count DESC, from_stage, to_stage;

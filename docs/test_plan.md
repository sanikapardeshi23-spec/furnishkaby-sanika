# Test Plan (`docs/test_plan.md`)

All test cases reference `--as-of 2026-11-16`, `rules_version = v1.0`, and exact identifiers from [config/rules.yaml](../config/rules.yaml) and [docs/data_quality_rules.md](../docs/data_quality_rules.md).

---

## 1. Routing & Precedence Test Matrix

| `id` | Scenario | Input Facts | Expected `stage` | Expected `team` | `priority` | Expected `secondary_flags` |
|---|---|---|---|---|---|---|
| `RT_01` | Open High-sev ticket + renewal in 20 days | Customer, `contract_end_date = 2026-12-06` (`+20d`), ticket `Open` + `High` | `Customer_Service_Risk` | `Service` | `P1` | `["RENEWAL_WINDOW_30D"]` |
| `RT_02` | Renewal ending **exactly on day 90** (`2027-02-14`) | Customer, no open High ticket, `contract_end_date = 2027-02-14` (`+90d`) | `Customer_Renewal_Window` | `Renewals` | `P2` | `[]` |
| `RT_03` | Renewal boundary **day 91** (`2027-02-15`) | Customer, `order_date = 2026-02-15`, `contract_end_date = 2027-02-15` (`+91d`) | `Customer_Active` | `Account Management` | `P3` | `[]` |
| `RT_04` | Renewal urgent boundary **day 30** (`2026-12-16`) | Customer, no open High ticket, `contract_end_date = 2026-12-16` (`+30d`) | `Customer_Renewal_Window` | `Renewals` | `P1` | `["RENEWAL_URGENT_30D"]` |
| `RT_05` | Onboarding customer **with an open opportunity** | Customer, `order_date = 2026-11-01` (`15d` ago), `contract_end_date = 2027-11-01`, open opp `Proposal` | `Customer_Onboarding` | `Customer Success (Onboarding)` | `P2` | `["OPEN_OPPORTUNITY"]` |
| `RT_06` | Onboarding boundary **exactly day 30** (`order_date = 2026-10-17`) vs **day 31** (`2026-10-16`) | Customer, `contract_end_date > +90d`; case A `30d` ago, case B `31d` ago | A: `Customer_Onboarding` / B: `Customer_Active` | A: `Customer Success (Onboarding)` / B: `Account Management` | A: `P2` / B: `P3` | `[]` |
| `RT_07` | Expired contract + open **Low-severity** ticket | Customer, `contract_end_date = 2026-10-01` (`< as_of`), ticket `Pending` + `Low` | `Customer_Lapsed` | `Win-back` | `P2` | `["OPEN_NON_HIGH_TICKET"]` |
| `RT_08` | Ticket opened **today** (`2026-11-16`), `Escalated` + `High` | Customer, `opened_date = 2026-11-16`, `status = Escalated`, `severity = High` | `Customer_Service_Risk` | `Service` | `P1` | `[]` |
| `RT_09` | Customer with expired 2025 order + active renewed 2026 order | Customer with `2026-07-06` AND `2027-07-06` end dates | `Customer_Active` | `Account Management` | `P3` | `["HAS_EXPIRED_PRIOR_ORDER"]` |
| `RT_10` | Opportunity Enterprise boundary (`company_size = 250` vs `249`) | Non-customer, open opp `Negotiation` `$20,000`; A: `250`, B: `249` | Both `Opportunity` | A: `Enterprise Sales` / B: `Inside Sales` | A: `P1` / B: `P2` | `[]` |
| `RT_11` | Opportunity Enterprise fallback via deal size (`company_size = NULL`, `amount = 50000`) | Non-customer, blank `company_size`, open opp `$50,000` | `Opportunity` | `Enterprise Sales` | `P1` | `[]` |
| `RT_12` | Lost / Disqualified lead with high historical score (`score = 80`) | Non-customer, no open opp, `lead_status = Disqualified`, `score = 80` | `Lost` | `Suppression / Archive` | `P4` | `["HIGH_HISTORICAL_SCORE"]` |
| `RT_13` | SQL boundaries (`score = 59`, `60`, `61`) with `lead_status = New` | Non-customer, `company_size = 100`, recent activities scoring `59`, `60`, `61` | `59`→`MQL`; `60,61`→`SQL` | `Inside Sales` | `P2` | `[]` |
| `RT_14` | SQL Enterprise (`score = 60`, `company_size = 250`) | Non-customer, `score = 60`, `company_size = 250` | `SQL` | `Enterprise Sales` | `P1` | `[]` |
| `RT_15` | Dormant boundary (`90d` vs `91d` since last activity, `score = 25`) | Non-customer, `score = 25`, `New`; A: `90d` ago, B: `91d` ago | A: `MQL` / B: `Dormant` | A: `Inside Sales` / B: `Reactivation` | A: `P2` / B: `P3` | B: `["STALE_MQL_SCORE"]` |
| `RT_16` | MQL boundaries (`score = 19` vs `20` vs `21`, `10d` ago) | Non-customer, `New`; `19`, `20`, `21` | `19`→`Subscriber`; `20,21`→`MQL` | `19`→`Marketing Nurture`; `20,21`→`Inside Sales` | `19`→`P4`; `20,21`→`P2` | `[]` |
| `RT_17` | Subscriber (`0` activities, `lead_status = New`) | Non-customer, `0` activities, `score = 0` | `Subscriber` | `Marketing Nurture` | `P4` | `[]` |
| `RT_18` | `Needs_Review` fallback | Non-customer, `0` orders, `lead_status = Converted` (post-dedupe anomaly) | `Needs_Review` | `RevOps / Manual Review` | `P3` | `[]` |

---

## 2. Data Quality, Deduplication, Warehouse & Differentiator Tests

- **`DQ_TEST_01` Email cleaning & quarantine:** Lowercases & trims `'  HANA.PATEL@BRIGHT-WORKS-57.EXAMPLE.COM '`; preserves `.example.com`; quarantines `""`, `"no-at-sign.com"`, `"john.doe@@mail.com"`, `"a@b"`, `"x y@z.com"` with `MISSING_EMAIL_ANON` / `INVALID_EMAIL`.
- **`DQ_TEST_02` Phone E.164 & placeholder:** Converts `"+91 9877834855"` → `"+919877834855"`, `"(885) 555-6147"` → `"+18855556147"`, `"12345"` → `NULL` with `INVALID_PHONE_PLACEHOLDER` flag.
- **`DQ_TEST_03` Date parsing & ambiguity:** Parses `YYYY-MM-DD`, `DD-Mon-YYYY`, `DD/MM/YYYY`; treats `"01/09/2026"` as `2026-09-01` + `AMBIGUOUS_DATE` flag; quarantines `"2026-12-23"` activity as `FUTURE_ACTIVITY_DATE`.
- **`DQ_TEST_04` Amounts & canonical maps:** `"$60,000"` → `60000.0`; `"india"`/`"IN"` → `"India"`; `"United States"`/`"US"` → `"USA"`; `"QUALIFIED"` → `"Qualified"`.
- **`DQ_TEST_05` Deduplication & child re-pointing:** Two leads sharing normalised email with **different activity sets/scores** merge deterministically (`completeness > recent created_date > lowest id`), backfill missing phone/owner, log `lead_id_map`, and re-point child activities/orders/tickets so combined score reflects all merged activities.
- **`DQ_TEST_06` Orphan & duplicate child quarantine:** `O00067:L7771`, `T00082:L7773`, `A00948:L7771` go to `rejects` (`ORPHAN_*`); duplicate `A00317` goes to `rejects` (`DUPLICATE_ACTIVITY`); zero silent drops (`in == clean + merged + rejected`).
- **`ENG_TEST_01` Idempotency:** Running the full pipeline twice for `--as-of 2026-11-16` yields identical row counts and identical row hashes across every DuckDB table and CSV queue (only `run_log` records a second execution entry).
- **`ENG_TEST_02` Determinism (clock-independence):** Two runs with `--as-of 2026-11-16` produce identical `lead_lifecycle`, `queue_rank`, and `lead_decision_trace` regardless of wall-clock time.
- **`ENG_TEST_03` Empty-input handling:** Empty child CSVs (header only) and empty `leads.csv` complete without crashing, log `0` rows, and produce empty valid queues.
- **`DIFF_TEST_01` Decision-trace completeness:** Every clean lead has exactly `14` rows in `lead_decision_trace` (one per rule), and the lowest `rule_order` with `matched = TRUE` equals `lead_lifecycle.rule_id` and `lead_lifecycle.stage`.
- **`DIFF_TEST_02` Trust-score bounds:** Every clean lead satisfies `0 <= trust_score <= 100`; penalties stack and floor cleanly at `0`; untouched clean record equals `100`.
- **`DIFF_TEST_03` Rule-change impact (`v1.0` → `v1.1`):** Raising `sql_threshold` from `60` to `70` moves only leads with `score` in `60..69` (and `lead_status != 'Qualified'`) from `SQL` → `MQL` in `rule_change_impact`, while `v1.0` rows in `lead_lifecycle` remain completely untouched.
- **`DIFF_TEST_04` Run-health drift detection:** First run records `flag = 'BASELINE'`; simulated second run with `reject_rate = 15%` (`> 10%`) or `clean_leads` drop of `30%` (`> 25%`) produces `flag = 'WARN'`.

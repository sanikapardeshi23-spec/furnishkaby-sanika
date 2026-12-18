# CRM Lifecycle ETL — Solution Overview

## 1. Problem & Approach
Raw CRM extracts (`leads.csv`, `activities.csv`, `opportunities.csv`, `orders.csv`, `tickets.csv`) cannot be routed reliably in a single shared queue: duplicate leads split engagement history, active high-severity support customers receive sales/renewal outreach, and expired contracts blur into active accounts.

To solve this reproducibly as of **`2026-11-16`** (passed strictly via `--as-of`, never read from the system clock), the pipeline separates **configuration** ([config/rules.yaml](../config/rules.yaml)) from pure Python **extract → clean → dedupe/re-point → score → classify/route → load** stages backed by a local DuckDB warehouse ([sql/schema.sql](../sql/schema.sql)).

---

## 2. Lifecycle Design & Precedence
Clean, deduplicated leads (`240` entities) are evaluated top-to-bottom against `14` ordered rules (`RULE_01` → `RULE_14`). **First match wins** so every lead receives exactly **one stage** and **one owning team**, while other matching conditions are preserved in `secondary_flags`:

1. **`Customer_Service_Risk` → `Service` (`P1`):** Customers (`>= 1` order) with an `Open`, `Pending`, or `Escalated` `High`-severity ticket (`7` leads). Outranks Renewals so support resolves blockers before commercial pitches (`L0123`, `L0139`, `L0175`).
2. **`Customer_Renewal_Window` → `Renewals` (`P1` if `<=30d`, else `P2`):** Healthy customers whose `MAX(contract_end_date)` falls within `0–90` days (`9` net leads; `12` total in window before `Service` hold).
3. **`Customer_Onboarding` → `Customer Success (Onboarding)` (`P2`):** Customers with `> 90` days left whose latest `order_date` is within `30` days (`15` leads). Outranks `Opportunity` so CS owns initial rollout while `OPEN_OPPORTUNITY` is flagged.
4. **`Customer_Active` → `Account Management` (`P3`):** Healthy steady-state customers (`16` leads). Contract state uses `MAX(contract_end_date)` so `4` renewed customers (`L0058`, `L0103`, `L0148`, `L0218`) with older expired orders remain `Customer_Active`.
5. **`Customer_Lapsed` → `Win-back` (`P2`):** Customers whose latest contract expired before `2026-11-16` (`15` net leads).
6. **`Opportunity` → `Enterprise Sales` (`P1`) or `Inside Sales` (`P2`):** Non-customers with open opportunities (`23` leads), split at `company_size >= 250` (fallback `amount >= $50,000`).
7. **`Lost` → `Suppression / Archive` (`P4`):** Non-customers with no open opp and `Lost`/`Disqualified` status or `Closed Lost` opp (`18` leads).
8. **`SQL` → `Enterprise Sales` (`P1`) or `Inside Sales` (`P2`):** Non-customers with `score >= 60` or `lead_status = 'Qualified'` (`54` leads).
9. **`Dormant` → `Reactivation` (`P3`):** Non-customers below SQL whose last valid activity is `> 90` days old (`10` leads).
10. **`MQL` → `Inside Sales` (`P2`):** Recent warm leads scoring `20–59` (`3` leads).
11. **`Subscriber` → `Marketing Nurture` (`P4`):** Early-stage or zero-activity clean leads (`70` leads).
12. **`Needs_Review` → `RevOps / Manual Review` (`P3`):** Catch-all safety net (`0` leads after dedupe).

---

## 3. Data Quality Findings & Handling
Profiling ([profiling/data_profile.md](../profiling/data_profile.md)) uncovered `33` unusable rows quarantined to [output/rejects.csv](../output/rejects.csv) with explicit `reason_code`s and **zero silent drops** (`rows_in == rows_out + rows_rejected` asserted at every stage):

- **Leads (`259 → 250 → 240`):** Quarantined `5` anonymous blank-email visitors (`L8000`–`L8004`, `MISSING_EMAIL_ANON`) and `4` broken emails (`L8500`–`L8503`, `INVALID_EMAIL`). Preserved valid synthetic `.example.com` domains (`250` leads). Merged `10` email-matched duplicate pairs (`L9000`–`L9009` ↔ `L0xxx`) deterministically (`completeness > created_date > lowest lead_id`) and re-pointed all `20` child activities.
- **Activities (`963 → 959 → 942`):** Quarantined `4` future-dated activities (`FUTURE_ACTIVITY_DATE`), removed `6` exact duplicate rows (`DUPLICATE_ACTIVITY`), and quarantined `11` orphan activities (`6` missing IDs `L7771`–`L7776`, `5` belonging to quarantined `L8000`–`L8004`).
- **Orders (`68 → 66`) & Tickets (`82 → 81`):** Quarantined `2` orphan orders (`L7771`, `L7772` — **\$18,000 USD** revenue at risk in [output/dq_impact.csv](../output/dq_impact.csv)) and `1` orphan `Open`/`High` ticket (`T00082:L7773`).
- **Fix-and-flag normalisations:** Normalised E.164 phones (`+91` default, `"12345"` → `NULL`), `$`/`commas` in amounts, `YYYY-MM-DD`/`DD-Mon-YYYY`/`DD/MM/YYYY` dates (`AMBIGUOUS_DATE` flagged), country/status casing, and `EVENT_BEFORE_LEAD_CREATED` (`52.94%` of orders predate CRM `created_date`; evaluated against cluster `first_seen_date`).

---

## 4. Key Results (`--as-of 2026-11-16`)
- **Team Workloads (`240` clean leads across `11` queues):** `Marketing Nurture` (`70`), `Inside Sales` (`43`), `Enterprise Sales` (`37`), `Suppression / Archive` (`18`), `Account Management` (`16`), `Customer Success (Onboarding)` (`15`), `Win-back` (`15`), `Reactivation` (`10`), `Renewals` (`9`), `Service` (`7`), `RevOps / Manual Review` (`0`).
- **Renewal Window CLV (Part C Q3):** **\$423,000 USD** across `12` customers (`\$298,000` across `9` in `Renewals`; `\$125,000` across `3` held in `Service`).
- **Best Lead Source (Part C Q4):** **Paid Search** at **67.65%** (`23/34` SQL-or-better), followed by **Trade Show** (`66.67%`, `20/30`).
- **Highest-Risk Open High-Severity Customer (Part C Q5):** `L0118` (**\$120,000**, `T00042 Open`), followed by `L0139` (**\$60,000**, `T00053 Escalated`) and `L0175` (**\$60,000**, `T00065 Open`).

---

## 5. How to Run & What Was Left Out
```bash
python -m venv venv && pip install -r requirements.txt
pytest -q
python -m src.pipeline --as-of 2026-11-16
python -m src.run_analytics
python -m src.simulate --as-of 2026-11-16 --from-rules config/rules.yaml --to-rules config/rules_v1_1.yaml
python -m src.control_room --as-of 2026-11-16
```
- **Left out:** Incremental CDC/watermark loading (documented as a scaling path in [docs/decisions.md](decisions.md); full daily snapshots were chosen for simplicity and correctness at CRM scale) and PQL/ticket-SLA analytics (source extracts lack product-usage events, `tickets.closed_date`, and `orders.status`).

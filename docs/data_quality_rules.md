# Data Quality Rules & Deduplication Policy

**Reference Date (`--as-of`):** `2026-11-16` | **Canonical Maps:** [config/rules.yaml](../config/rules.yaml)

## Quarantine Policy
**Reject only when a record is unusable; prefer fix and flag.**
- A lead is **quarantined** only when it has no usable email (missing or syntactically invalid), because email is the primary contact & deduplication key and unusable emails cannot be routed safely.
- A child record (`activities`, `opportunities`, `orders`, `tickets`) is **quarantined** only when its `lead_id` does not resolve to any surviving clean lead (orphan or parent was quarantined), its primary key is missing, its core date/amount is unparseable/invalid, or its `activity_date > as_of_date`.
- Formatting quirks (`$60,000`, `DD/MM/YYYY`, `india`, `'  HANA.PATEL@... '`), placeholder phones (`12345`), missing `owner`/`company_size`, and `event_date < leads.created_date` are **cleaned/normalised and flagged** (lowering `trust_score`), never silently dropped.

---

## 1. Field-Level Data Quality Rules

| `rule_id` | `file.column` | Check | Action | `reason_code` | Example (`before -> after`) |
|---|---|---|---|---|---|
| `DQ_01` | `*.all_text` | Leading/trailing whitespace in string fields | `NORMALISE` | `TRIM_WHITESPACE` | `'  HANA.PATEL@... '` → `'HANA.PATEL@...'` |
| `DQ_02` | `*.all_text` | Hidden null tokens (`""`, `"N/A"`, `"null"`, `"none"`, `"-"`, `"?"`, `"unknown"`, case-insensitive) | `NORMALISE` | `HIDDEN_NULL_TO_NULL` | `"N/A"` → `NULL` |
| `DQ_03` | `leads.email` | Missing / null email (e.g., `L8000`–`L8004`) | `QUARANTINE` | `MISSING_EMAIL_ANON` | `""` → `rejects` |
| `DQ_04` | `leads.email` | Invalid email syntax (no `@`, `@@`, spaces, missing TLD; e.g. `L8500`–`L8503`) | `QUARANTINE` | `INVALID_EMAIL` | `"john.doe@@mail.com"` → `rejects` |
| `DQ_05` | `leads.email` | Valid syntax with uppercase characters (preserve synthetic `.example.com` domains) | `NORMALISE` | `UNNORMALISED_EMAIL` | `"Liam.Muller@Orbit-Logistics-34.Example.Com"` → `"liam.muller@orbit-logistics-34.example.com"` |
| `DQ_06` | `leads.phone` | Placeholder / all-same-digit / `< 10` digits (`12345`) | `NORMALISE` + `FLAG` | `INVALID_PHONE_PLACEHOLDER` | `"12345"` → `NULL` (trust penalty `-10`) |
| `DQ_07` | `leads.phone` | Missing phone | `FLAG` | `MISSING_PHONE` | `""` → `NULL` (trust penalty `-10`) |
| `DQ_08` | `leads.phone` | Valid phone formatted with spaces, parens, or missing country code; format E.164 (India `+91` default for bare 10-digit Indian mobiles or `country='India'`; `+1` for `(xxx) xxx-xxxx` US pattern / `country='USA'`) | `NORMALISE` | `UNNORMALISED_PHONE` | `"+91 9877834855"` → `"+919877834855"`; `"(885) 555-6147"` → `"+18855556147"` |
| `DQ_09` | `*.date_cols` | Mixed formats (`YYYY-MM-DD`, `DD/MM/YYYY`, `DD-Mon-YYYY`) | `NORMALISE` | `MIXED_DATE_FORMAT` | `"25-Dec-2026"` → `"2026-12-25"` |
| `DQ_10` | `*.date_cols` | Ambiguous slash date (`NN/NN/YYYY` where both parts `<= 12`): parse as `DD/MM/YYYY` per Data Dictionary | `NORMALISE` + `FLAG` | `AMBIGUOUS_DATE` | `"01/09/2026"` → `"2026-09-01"` (trust penalty `-10`) |
| `DQ_11` | `*.date_cols` | Unparseable date or absurdly old (`< 2015-01-01`) | `QUARANTINE` | `INVALID_DATE` | `"32/13/2026"` → `rejects` |
| `DQ_12` | `activities.activity_date` | Activity date after `--as-of` (`> 2026-11-16`, e.g., `A00954`) | `QUARANTINE` | `FUTURE_ACTIVITY_DATE` | `"2026-12-23"` → `rejects` (excluded from scoring) |
| `DQ_13` | `leads.created_date`, `orders.order_date`, `tickets.opened_date` | Event/creation date after `--as-of` (`> 2026-11-16`; note open opp `close_date` and `contract_end_date` are legitimately future) | `QUARANTINE` | `FUTURE_EVENT_DATE` | `"2026-12-01"` → `rejects` |
| `DQ_14` | `opportunities.close_date` | Closed opp (`Closed Won`/`Closed Lost`) with `close_date > as_of_date` | `FLAG` | `CLOSED_OPP_FUTURE_DATE` | `"2027-01-10"` → flagged for review |
| `DQ_15` | `activities`, `opps`, `orders`, `tickets` | Child event/order date earlier than merged cluster's earliest `first_seen_date` (`MIN(created_date)`) | `FLAG` | `EVENT_BEFORE_LEAD_CREATED` | `O00003 (2026-04-05) < L0006 (2026-06-02)` → kept + flagged |
| `DQ_16` | `opps.amount`, `orders.amount` | Currency symbols (`$`) and thousands commas | `NORMALISE` | `FORMATTED_AMOUNT` | `"$60,000"` → `60000.00` (USD) |
| `DQ_17` | `opps.amount`, `orders.amount` | Non-numeric, negative, or `Closed Won` / `order` with `<= 0` or missing amount | `QUARANTINE` | `INVALID_AMOUNT` | `"-500"` or `"abc"` → `rejects` |
| `DQ_18` | `leads.country` | Mixed casing/codes (`IN`, `india`, `US`, `United States`, `United Kingdom`) | `NORMALISE` | `UNNORMALISED_COUNTRY` | `"india"` → `"India"`, `"US"` → `"USA"`, `"United Kingdom"` → `"UK"` |
| `DQ_19` | `leads.lead_status` | Mixed casing (`new`, `NEW`, `qualified`, `WORKING`) | `NORMALISE` | `UNNORMALISED_STATUS` | `"QUALIFIED"` → `"Qualified"` |
| `DQ_20` | `leads.lead_status` | Value not in Data Dictionary canonical set | `DEFAULT` + `FLAG` | `UNKNOWN_LEAD_STATUS` | `"Prospect"` → `"Needs_Review"` trigger |
| `DQ_21` | `leads.source` | Blank or unknown source | `DEFAULT` + `FLAG` | `UNKNOWN_SOURCE` | `""` → `"Unknown"` |
| `DQ_22` | `leads.owner` | Blank owner (`87` leads) | `DEFAULT` + `FLAG` | `UNASSIGNED_OWNER` | `""` → `"Unassigned"` (trust penalty `-5`) |
| `DQ_23` | `leads.company_size` | Blank (`18` leads) or non-integer | `DEFAULT` + `FLAG` | `MISSING_COMPANY_SIZE` | `""` → `NULL` (fallback to deal size; trust penalty `-10`) |
| `DQ_24` | `activities.activity_type`, `opps.stage`, `tickets.status`, `tickets.severity` | Case variant vs unknown dictionary value | `NORMALISE` / `QUARANTINE` | `INVALID_CATEGORY` | `"high"` → `"High"`; unknown → `rejects` |
| `DQ_25` | `activities.activity_id` | Exact duplicate rows (`A00317`, `A00586`, etc. — 6 extra rows) | `QUARANTINE` (dedupe log) | `DUPLICATE_ACTIVITY` | 2nd identical `A00317` → `rejects` (`DUPLICATE_ACTIVITY`) |
| `DQ_26` | `*.pk` | Duplicate primary key with conflicting attributes | `QUARANTINE` | `DUPLICATE_PRIMARY_KEY` | conflicting PK → `rejects` |
| `DQ_27` | `activities`, `opps`, `orders`, `tickets` | `lead_id` missing from `leads.csv` (or belonging to quarantined lead) | `QUARANTINE` | `ORPHAN_RECORD` | `O00067:L7771`, `T00082:L7773`, `A00948:L7771` → `rejects` (`ORPHAN_ORDER` / `ORPHAN_TICKET` / `ORPHAN_ACTIVITY`) |
| `DQ_28` | `orders.contract_end_date` | Missing `contract_end_date` or `contract_end_date < order_date` | `QUARANTINE` | `INVALID_CONTRACT_DATES` | `end < order_date` → `rejects` |
| `DQ_29` | `tickets` | Note: `closed_date` column absent in raw `tickets.csv` | `FLAG` (schema limitation) | `NO_TICKET_CLOSED_DATE` | Documented in `decisions.md` |

---

## 2. Lead Deduplication & Child Re-Pointing Policy

1. **Match Key Order (Union-Find Clustering):**
   - **Step 1 (Primary Key):** Normalised `email` (`strip().lower()`), after quarantining missing/invalid emails (`DQ_03`, `DQ_04`).
   - **Step 2 (Secondary Key):** Normalised E.164 `phone`, **only** when `phone` is non-null and valid (`>= 10` digits and not placeholder `12345`).
   - Connected components form one entity cluster (in raw data: `259` raw leads → `9` quarantined [`L8000`–`L8004`, `L8500`–`L8503`] → `250` valid leads → `10` duplicate clusters of size 2 [`L9000`–`L9009` paired with `L0xxx`] → **`240` unique clean leads**).

2. **Survivor Selection (Deterministic):**
   Within each cluster, sort candidates by:
   1. **Highest completeness score** (count of non-null fields among `phone`, `company`, `company_size`, `industry`, `country`, `owner`).
   2. **Most recent `created_date`** (if completeness ties — ensures fresher contact metadata wins when equally complete).
   3. **Lowest `lead_id`** lexicographically (deterministic final tie-break, e.g., `L0064` over `L9003`).

3. **Conflict Merge Policy:**
   - Start with the survivor row's attributes.
   - Backfill any blank/null fields (`phone`, `company_size`, `owner`, `industry`, `country`) from non-survivor rows in priority order.
   - If two non-null values conflict on `lead_status` or `owner`, keep the more advanced lifecycle `lead_status` (`Converted > Qualified > Working > New > Lost > Disqualified`) and most recent non-null `owner`, and record `DUPLICATE_MERGED_CONFLICT` (`-15` trust score penalty).
   - Keep `MIN(created_date)` across the cluster as `first_seen_date` alongside survivor's `created_date`.

4. **`lead_id_map` & Child Re-Pointing:**
   - Every valid raw `lead_id` is recorded in `lead_id_map (raw_lead_id, survivor_lead_id, match_key, is_survivor, has_conflict, as_of_date)`.
   - All clean `activities`, `opportunities`, `orders`, and `tickets` join `lead_id_map` on `raw_lead_id = lead_id` to replace `lead_id` with `survivor_lead_id` (preserving `raw_lead_id` for auditability). In the raw dataset, this re-points **20 activities** from `L9000`–`L9009` to their `L0xxx` survivors so zero engagement history is lost.

---

## 3. `UNNORMALISED_*` Flag Semantics & Trust Penalty Rationale

- **What `UNNORMALISED_*` means:** Flags such as `UNNORMALISED_EMAIL`, `UNNORMALISED_PHONE`, `UNNORMALISED_COUNTRY`, `UNNORMALISED_STATUS`, and `UNNORMALISED_CATEGORY` mean **"the raw input value was non-canonical and was automatically normalised during cleaning"** (e.g., `"india"` → `"India"`, `"  HANA.PATEL@... "` → `"hana.patel@..."`). They are audit breadcrumbs, not leftover dirty values.
- **Why automated fixes still subtract from `trust_score`:** Even when a field is repaired, upstream formatting drift indicates lower source reliability or introduces residual ambiguity:
  - `unnormalised_email_or_case (-5)`: signals manual/unvalidated CRM entry (minor penalty).
  - `missing_owner (-5)` & `missing_country_or_industry (-5)`: missing routing/segmentation metadata.
  - `missing_phone (-10)` & `missing_company_size (-10)`: removes a secondary dedupe/reachability key or forces deal-size fallback for Enterprise vs Inside routing.
  - `ambiguous_slash_date (-10)`: `NN/NN/YYYY` with both parts `<= 12` was parsed as `DD/MM/YYYY` by convention and could be off if the source rep entered `MM/DD/YYYY`.
  - `event_before_lead_created (-10)`: child event predating `first_seen_date` signals CRM backfill/import mismatch.
  - `duplicate_merged_conflict (-15)`: highest penalty because merged duplicates disagreed on status, owner, or phone.

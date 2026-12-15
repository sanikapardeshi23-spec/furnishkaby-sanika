# CRM Lifecycle ETL — Raw Data Profiling Report

- **Reference date (`--as-of`)**: `2026-11-16`
- **Read mode**: `pandas.read_csv(..., dtype=str, keep_default_na=False)` (no silent coercion)

## 1. File Overview

| File | Size (bytes) | Encoding | Delimiter | Rows | Cols | Blank Rows |
|---|---:|---|---|---:|---:|---:|
| `leads.csv` | 34517 | utf-8 (no BOM) | `','` | 259 | 13 | 0 |
| `activities.csv` | 32718 | utf-8 (no BOM) | `','` | 963 | 4 | 0 |
| `opportunities.csv` | 4173 | utf-8 (no BOM) | `','` | 99 | 5 | 0 |
| `orders.csv` | 2893 | utf-8 (no BOM) | `','` | 68 | 5 | 0 |
| `tickets.csv` | 3032 | utf-8 (no BOM) | `','` | 82 | 5 | 0 |

## 2. Per-File Column Profiles

### `leads.csv` (259 rows × 13 cols)

| Column | Empty | WS-Only | Hidden Null | Total Null (%) | Lead/Trail WS | Distinct (non-null) | Min | Max | Top 3 Values |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| `lead_id` | 0 | 0 | 0 | 0 (0.0%) | 0 | 259 | L0001 | L9009 | `L0001` (1), `L0002` (1), `L0003` (1) |
| `first_name` | 0 | 0 | 0 | 0 (0.0%) | 0 | 22 | Aarav | Zara | `Dev` (22), `Emma` (17), `Noah` (17) |
| `last_name` | 0 | 0 | 0 | 0 (0.0%) | 0 | 29 | Brown | Walker | `Brown` (20), `Roy` (18), `Costa` (16) |
| `email` | 5 | 0 | 0 | 5 (1.93%) | 5 | 254 |   DEV.ROY@NOVA-FOODS-46.EXAMPLE.COM  | zara.walker@zen-labs-30.example.com | `emma.roy@zen-studio-41.example.com` (1), `priya.fox@summit-finance-27.example.com` (1), `kabir.silva@cedar-studio-2.example.com` (1) |
| `phone` | 82 | 0 | 0 | 82 (31.66%) | 0 | 112 | (204) 555-6131 | 12345 | `12345` (66), `(885) 555-6147` (1), `+91 9877834855` (1) |
| `company` | 5 | 0 | 0 | 5 (1.93%) | 0 | 241 | Apex Finance 36 | Zen Works 99 | `Test Co` (4), `Nova Works 38` (2), `Zen Labs 41` (2) |
| `company_size` | 18 | 0 | 0 | 18 (6.95%) | 0 | 11 | 10.0 | 3000.0 | `150` (29), `650` (26), `12` (26) |
| `industry` | 5 | 0 | 0 | 5 (1.93%) | 0 | 6 | Education | Software | `Manufacturing` (46), `Software` (45), `Retail` (43) |
| `country` | 5 | 0 | 0 | 5 (1.93%) | 0 | 10 | Germany | india | `India` (31), `USA` (30), `india` (29) |
| `source` | 0 | 0 | 0 | 0 (0.0%) | 0 | 7 | Outbound | Website | `Website` (48), `Webinar` (36), `Partner` (36) |
| `lead_status` | 0 | 0 | 0 | 0 (0.0%) | 0 | 17 | CONVERTED | working | `New` (83), `Converted` (57), `Qualified` (38) |
| `created_date` | 0 | 0 | 0 | 0 (0.0%) | 0 | 189 | 2025-04-01 | 2026-11-15 | `2026-11-12` (7), `2026-09-08` (6), `2026-10-22` (5) |
| `owner` | 87 | 0 | 0 | 87 (33.59%) | 0 | 4 | a.rao | s.ali | `m.chen` (46), `k.dsouza` (43), `s.ali` (42) |

### `activities.csv` (963 rows × 4 cols)

| Column | Empty | WS-Only | Hidden Null | Total Null (%) | Lead/Trail WS | Distinct (non-null) | Min | Max | Top 3 Values |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| `activity_id` | 0 | 0 | 0 | 0 (0.0%) | 0 | 957 | A00001 | A00957 | `A00317` (2), `A00586` (2), `A00646` (2) |
| `lead_id` | 0 | 0 | 0 | 0 (0.0%) | 0 | 232 | L0001 | L9009 | `L0048` (14), `L0105` (14), `L0079` (13) |
| `activity_type` | 0 | 0 | 0 | 0 (0.0%) | 0 | 6 | call | web_visit | `web_visit` (364), `email_open` (201), `form_submit` (132) |
| `activity_date` | 0 | 0 | 0 | 0 (0.0%) | 0 | 237 | 2025-10-17 | 2026-12-23 | `2026-10-02` (22), `2026-11-15` (22), `2026-10-27` (21) |

### `opportunities.csv` (99 rows × 5 cols)

| Column | Empty | WS-Only | Hidden Null | Total Null (%) | Lead/Trail WS | Distinct (non-null) | Min | Max | Top 3 Values |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| `opp_id` | 0 | 0 | 0 | 0 (0.0%) | 0 | 99 | P00001 | P00099 | `P00001` (1), `P00002` (1), `P00003` (1) |
| `lead_id` | 0 | 0 | 0 | 0 (0.0%) | 0 | 99 | L0001 | L0240 | `L0001` (1), `L0005` (1), `L0006` (1) |
| `stage` | 0 | 0 | 0 | 0 (0.0%) | 0 | 5 | Closed Lost | Qualification | `Closed Won` (62), `Closed Lost` (14), `Qualification` (9) |
| `amount` | 0 | 0 | 0 | 0 (0.0%) | 0 | 20 | 5000.0 | 120000.0 | `12000` (15), `5000` (11), `120000` (11) |
| `close_date` | 0 | 0 | 0 | 0 (0.0%) | 0 | 90 | 2025-01-30 | 2027-03-10 | `2026-10-30` (2), `2025-04-06` (2), `2026-04-10` (2) |

### `orders.csv` (68 rows × 5 cols)

| Column | Empty | WS-Only | Hidden Null | Total Null (%) | Lead/Trail WS | Distinct (non-null) | Min | Max | Top 3 Values |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| `order_id` | 0 | 0 | 0 | 0 (0.0%) | 0 | 68 | O00001 | O00068 | `O00001` (1), `O00002` (1), `O00003` (1) |
| `lead_id` | 0 | 0 | 0 | 0 (0.0%) | 0 | 64 | L0001 | L7772 | `L0058` (2), `L0103` (2), `L0148` (2) |
| `order_date` | 0 | 0 | 0 | 0 (0.0%) | 0 | 62 | 2025-01-30 | 2026-11-12 | `2026-10-30` (2), `2025-04-06` (2), `2026-04-10` (2) |
| `amount` | 0 | 0 | 0 | 0 (0.0%) | 0 | 12 | 5000.0 | 120000.0 | `12000` (15), `24000` (13), `120000` (11) |
| `contract_end_date` | 0 | 0 | 0 | 0 (0.0%) | 0 | 61 | 2026-01-30 | 2027-11-12 | `2027-10-27` (2), `2026-04-06` (2), `2027-04-10` (2) |

### `tickets.csv` (82 rows × 5 cols)

| Column | Empty | WS-Only | Hidden Null | Total Null (%) | Lead/Trail WS | Distinct (non-null) | Min | Max | Top 3 Values |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| `ticket_id` | 0 | 0 | 0 | 0 (0.0%) | 0 | 82 | T00001 | T00082 | `T00001` (1), `T00002` (1), `T00003` (1) |
| `lead_id` | 0 | 0 | 0 | 0 (0.0%) | 0 | 51 | L0001 | L7773 | `L0005` (3), `L0118` (3), `L0187` (3) |
| `opened_date` | 0 | 0 | 0 | 0 (0.0%) | 0 | 70 | 2026-01-23 | 2026-11-14 | `2026-11-09` (3), `2026-11-11` (3), `2026-08-19` (3) |
| `status` | 0 | 0 | 0 | 0 (0.0%) | 0 | 4 | Closed | Pending | `Closed` (64), `Open` (8), `Pending` (7) |
| `severity` | 0 | 0 | 0 | 0 (0.0%) | 0 | 3 | High | Medium | `High` (35), `Medium` (26), `Low` (21) |

## 3. Leads Profiling (`leads.csv`)

### Email Issues
- **contains_spaces**: 6 (2.32%) — examples: `["'  HANA.PATEL@BRIGHT-WORKS-57.EXAMPLE.COM '", "'  DEV.SILVA@SUMMIT-WORKS-27.EXAMPLE.COM '", "'  NOAH.LEE@ZEN-FOODS-47.EXAMPLE.COM '", "'  SOFIA.PATEL@ZEN-FOODS-85.EXAMPLE.COM '", "'  DEV.ROY@NOVA-FOODS-46.EXAMPLE.COM '"]`
- **has_uppercase**: 10 (3.86%) — examples: `['Liam.Muller@Orbit-Logistics-34.Example.Com', '  HANA.PATEL@BRIGHT-WORKS-57.EXAMPLE.COM ', 'Isha.Singh@Pioneer-Labs-57.Example.Com', '  DEV.SILVA@SUMMIT-WORKS-27.EXAMPLE.COM ', 'Lucas.Nguyen@Nova-Works-38.Example.Com']`
- **invalid_syntax**: 2 (0.77%) — examples: `['a@b', 'x y@z.com']`
- **missing**: 5 (1.93%) — examples: `["''"]`
- **multiple_at_symbols**: 1 (0.39%) — examples: `['john.doe@@mail.com']`
- **no_at_symbol**: 1 (0.39%) — examples: `['no-at-sign.com']`
- **test_or_fake_domain**: 250 (96.53%) — examples: `['emma.roy@zen-studio-41.example.com', 'priya.fox@summit-finance-27.example.com', 'kabir.silva@cedar-studio-2.example.com', 'omar.costa@summit-systems-21.example.com', 'lucas.smith@nova-finance-83.example.com']`

### Phone Issues
- **null_or_empty**: 82 (31.66%) — examples: `["''"]`
- **sequential_placeholder**: 66 (25.48%) — examples: `['12345']`
- **too_short_lt_10_digits**: 66 (25.48%) — examples: `['12345']`

### Created Date Issues
- **ambiguous_dd_mm_vs_mm_dd**: 6 (2.32%) — examples: `['01/09/2026', '06/07/2026', '05/07/2026', '12/08/2025', '06/09/2026']`

### Company Size Issues
- **iqr_high_outliers**: 23 (8.88%) — examples: `['3000.0']`
- **missing**: 18 (6.95%) — examples: `["L0023:''", "L0028:''", "L0034:''", "L0045:''", "L0081:''"]`

### Phone Formats Present
- `null_or_empty`: 82 (31.66%)
- `digits_or_other_plain`: 66 (25.48%)
- `starts_with_+91`: 64 (24.71%)
- `has_brackets`: 47 (18.15%)

### Created Date Formats Present
- `YYYY-MM-DD`: 241 (93.05%)
- `DD/MM/YYYY`: 11 (4.25%)
- `DD-Mon-YYYY`: 7 (2.7%)

### Categorical Variants (`country`, `industry`, `lead_status`, `source`, `owner`)
- **`country`**: `India`=31, `USA`=30, `india`=29, `US`=27, `UK`=26, `United Kingdom`=25, `IN`=25, `United States`=21, `Germany`=20, `UAE`=20, `''`=5
- **`industry`**: `Manufacturing`=46, `Software`=45, `Retail`=43, `Healthcare`=42, `Financial Services`=40, `Education`=38, `''`=5
- **`lead_status`**: `New`=83, `Converted`=57, `Qualified`=38, `Working`=20, `new`=12, `Disqualified`=11, `qualified`=7, `NEW`=6, `Lost`=5, `QUALIFIED`=4, `converted`=4, `CONVERTED`=3, `working`=3, `lost`=2, `WORKING`=2, `DISQUALIFIED`=1, `LOST`=1
- **`source`**: `Website`=48, `Webinar`=36, `Partner`=36, `Paid Search`=35, `Referral`=35, `Trade Show`=35, `Outbound`=34
- **`owner`**: `''`=87, `m.chen`=46, `k.dsouza`=43, `s.ali`=42, `a.rao`=41
- **`state` / `city`**: Not present in `leads.csv`.

### Lead Duplicates
- Exact duplicate rows: 0 (0.0%)
- Exact duplicate rows (excluding `lead_id`): 0
- Duplicate primary keys (`lead_id`): 0
- Duplicate normalised email clusters: 10 clusters (20 rows, 10 extra) — examples: `["dev.roy@nova-foods-46.example.com: ['L0211', 'L9009']", "dev.silva@summit-works-27.example.com: ['L0064', 'L9003']", "ethan.muller@zen-labs-41.example.com: ['L0050', 'L9008']", "hana.patel@bright-works-57.example.com: ['L0134', 'L9001']", "isha.singh@pioneer-labs-57.example.com: ['L0189', 'L9002']"]`
- Duplicate plus-stripped email clusters: 10 clusters (10 extra)
- Duplicate valid normalised phone clusters: 0 clusters (0 rows) — examples: `[]`
- Conflicting email duplicates (different name or company): 0 (0.0% of dup clusters) — examples: `[]`
- Combined email+phone cluster size distribution: `{'1': 239, '2': 10}`
- Combined unique entities: 249 (non-survivor `lead_id`s: 10)

## 4. Child Tables (`activities`, `opportunities`, `orders`, `tickets`)

### `activities.csv`
- PK duplicates: 12 | Exact row duplicates: 12 (examples: `['A00317', 'A00586', 'A00646', 'A00725', 'A00791']`)
- Orphans (missing `lead_id` in `leads.csv`): 6 (0.62%) across 6 distinct `lead_id`s — examples: `['A00948:L7771', 'A00949:L7772', 'A00950:L7773', 'A00951:L7774', 'A00952:L7775']`
- Linked to non-survivor duplicate `lead_id`: 20 (2.08%) — examples: `['A00923:L9000', 'A00924:L9000', 'A00925:L9001', 'A00926:L9001', 'A00927:L9002']`
- Dates (`activity_date`) formats: `[{'format': 'YYYY-MM-DD', 'count': 841, 'pct': 87.33}, {'format': 'DD-Mon-YYYY', 'count': 62, 'pct': 6.44}, {'format': 'DD/MM/YYYY', 'count': 60, 'pct': 6.23}]`
  - after_as_of: 4 (0.42%) — examples: `['A00954:2026-12-23', 'A00955:2026-12-01', 'A00956:2026-12-18', 'A00957:2026-11-26']`
  - ambiguous_dd_mm_vs_mm_dd: 26 (2.7%) — examples: `['A00017:04/10/2026', 'A00057:12/10/2026', 'A00095:01/10/2026', 'A00104:07/10/2026', 'A00128:07/08/2026']`
  - before_lead_created_date: 64 (6.65%) — examples: `['A00048(L0017): 2026-09-27 < 2026-10-11', 'A00049(L0017): 2026-09-28 < 2026-10-11', 'A00106(L0034): 2026-04-20 < 2026-05-30', 'A00107(L0034): 2026-05-03 < 2026-05-30', 'A00153(L0046): 2026-10-02 < 2026-10-19']`
- Categorical `activity_type` variants: `web_visit`=364, `email_open`=201, `form_submit`=132, `call`=114, `meeting`=97, `demo_request`=55
  - Case inconsistent with dictionary: 0 | Not in dictionary: 0 (examples: `[]`)
- Logical checks: `{}`

### `opportunities.csv`
- PK duplicates: 0 | Exact row duplicates: 0 (examples: `[]`)
- Orphans (missing `lead_id` in `leads.csv`): 0 (0.0%) across 0 distinct `lead_id`s — examples: `[]`
- Linked to non-survivor duplicate `lead_id`: 0 (0.0%) — examples: `[]`
- Dates (`close_date`) formats: `[{'format': 'YYYY-MM-DD', 'count': 85, 'pct': 85.86}, {'format': 'DD/MM/YYYY', 'count': 10, 'pct': 10.1}, {'format': 'DD-Mon-YYYY', 'count': 4, 'pct': 4.04}]`
  - after_as_of: 23 (23.23%) — examples: `['P00005:2026-12-02', 'P00006:2027-02-23', 'P00015:2027-02-16', 'P00017:17/01/2027', 'P00021:2027-02-06']`
  - ambiguous_dd_mm_vs_mm_dd: 5 (5.05%) — examples: `['P00002:11/08/2026', 'P00036:02/02/2027', 'P00048:09/06/2026', 'P00054:03/12/2026', 'P00078:06/08/2026']`
  - before_lead_created_date: 33 (33.33%) — examples: `['P00003(L0006): 2026-04-05 < 2026-06-02', 'P00007(L0019): 2025-12-25 < 2026-02-23', 'P00008(L0021): 2026-01-04 < 2026-07-12', 'P00011(L0029): 2025-04-06 < 2026-01-28', 'P00014(L0032): 2026-04-10 < 2026-07-13']`
- Amount currency tokens: `{'$': 9}` | IQR summary: `{'q1': 12000.0, 'median': 24000.0, 'q3': 60000.0, 'iqr': 48000.0, 'low_fence': -60000.0, 'high_fence': 132000.0, 'outlier_count': 0, 'outlier_pct': 0.0, 'outlier_examples': []}`
  - has_comma: 9 (9.09%) — examples: `['P00013:$60,000', 'P00016:$80,000', 'P00022:$60,000', 'P00023:$120,000', 'P00028:$60,000']`
  - has_currency_symbol: 9 (9.09%) — examples: `['P00013:$60,000', 'P00016:$80,000', 'P00022:$60,000', 'P00023:$120,000', 'P00028:$60,000']`
- Categorical `stage` variants: `Closed Won`=62, `Closed Lost`=14, `Qualification`=9, `Negotiation`=8, `Proposal`=6
  - Case inconsistent with dictionary: 0 | Not in dictionary: 0 (examples: `[]`)
- Logical checks: `{'won_opportunity_without_positive_amount': {'count': 0, 'pct': 0.0, 'examples': []}, 'closed_opportunity_with_future_close_date': {'count': 0, 'pct': 0.0, 'examples': []}}`

### `orders.csv`
- PK duplicates: 0 | Exact row duplicates: 0 (examples: `[]`)
- Orphans (missing `lead_id` in `leads.csv`): 2 (2.94%) across 2 distinct `lead_id`s — examples: `['O00067:L7771', 'O00068:L7772']`
- Linked to non-survivor duplicate `lead_id`: 0 (0.0%) — examples: `[]`
- Dates (`order_date`) formats: `[{'format': 'YYYY-MM-DD', 'count': 63, 'pct': 92.65}, {'format': 'DD/MM/YYYY', 'count': 3, 'pct': 4.41}, {'format': 'DD-Mon-YYYY', 'count': 2, 'pct': 2.94}]`
  - ambiguous_dd_mm_vs_mm_dd: 1 (1.47%) — examples: `['O00036:10/11/2026']`
  - before_lead_created_date: 36 (52.94%) — examples: `['O00003(L0006): 2026-04-05 < 2026-06-02', 'O00005(L0019): 2025-12-25 < 2026-02-23', 'O00006(L0021): 2026-01-04 < 2026-07-12', 'O00008(L0029): 2025-04-06 < 2026-01-28', 'O00011(L0032): 2026-04-10 < 2026-07-13']`
- Dates (`contract_end_date`) formats: `[{'format': 'YYYY-MM-DD', 'count': 56, 'pct': 82.35}, {'format': 'DD-Mon-YYYY', 'count': 7, 'pct': 10.29}, {'format': 'DD/MM/YYYY', 'count': 5, 'pct': 7.35}]`
  - after_as_of: 46 (67.65%) — examples: `['O00001:30/10/2027', 'O00002:2027-08-11', 'O00003:2027-04-05', 'O00004:2027-10-27', 'O00005:25-Dec-2026']`
  - ambiguous_dd_mm_vs_mm_dd: 2 (2.94%) — examples: `['O00010:03/01/2027', 'O00032:04/06/2027']`
  - before_lead_created_date: 6 (8.82%) — examples: `['O00019(L0058): 2026-07-06 < 2026-07-08', 'O00035(L0116): 30/01/2026 < 2026-03-27', 'O00041(L0130): 13-Apr-2026 < 2026-05-08', 'O00050(L0165): 2026-04-06 < 2026-07-05', 'O00056(L0187): 2026-04-13 < 2026-08-20']`
- Amount currency tokens: `{'$': 11}` | IQR summary: `{'q1': 12000.0, 'median': 24000.0, 'q3': 60000.0, 'iqr': 48000.0, 'low_fence': -60000.0, 'high_fence': 132000.0, 'outlier_count': 0, 'outlier_pct': 0.0, 'outlier_examples': []}`
  - has_comma: 11 (16.18%) — examples: `['O00004:$24,000', 'O00005:$120,000', 'O00006:$60,000', 'O00010:$60,000', 'O00012:$5,000']`
  - has_currency_symbol: 11 (16.18%) — examples: `['O00004:$24,000', 'O00005:$120,000', 'O00006:$60,000', 'O00010:$60,000', 'O00012:$5,000']`
- Logical checks: `{'order_without_contract_end_date': {'count': 0, 'pct': 0.0, 'examples': []}, 'contract_end_before_order_date': {'count': 0, 'pct': 0.0, 'examples': []}, 'note_order_status_column': 'orders.csv has no status column in raw extract'}`

### `tickets.csv`
- PK duplicates: 0 | Exact row duplicates: 0 (examples: `[]`)
- Orphans (missing `lead_id` in `leads.csv`): 1 (1.22%) across 1 distinct `lead_id`s — examples: `['T00082:L7773']`
- Linked to non-survivor duplicate `lead_id`: 0 (0.0%) — examples: `[]`
- Dates (`opened_date`) formats: `[{'format': 'YYYY-MM-DD', 'count': 74, 'pct': 90.24}, {'format': 'DD/MM/YYYY', 'count': 5, 'pct': 6.1}, {'format': 'DD-Mon-YYYY', 'count': 3, 'pct': 3.66}]`
  - ambiguous_dd_mm_vs_mm_dd: 3 (3.66%) — examples: `['T00037:12/09/2026', 'T00047:01/08/2026', 'T00068:02/08/2026']`
  - before_lead_created_date: 20 (24.39%) — examples: `['T00008(L0019): 2026-02-09 < 2026-02-23', 'T00009(L0021): 2026-05-21 < 2026-07-12', 'T00010(L0021): 2026-02-08 < 2026-07-12', 'T00014(L0032): 2026-06-14 < 2026-07-13', 'T00021(L0041): 09-Feb-2026 < 2026-07-06']`
- Categorical `status` variants: `Closed`=64, `Open`=8, `Pending`=7, `Escalated`=3
  - Case inconsistent with dictionary: 0 | Not in dictionary: 0 (examples: `[]`)
- Categorical `severity` variants: `High`=35, `Medium`=26, `Low`=21
  - Case inconsistent with dictionary: 0 | Not in dictionary: 0 (examples: `[]`)
- Logical checks: `{'note_closed_date_column': 'tickets.csv has no closed_date column in raw extract, so closed-without-closed_date, open-with-closed_date, and closed-before-opened cannot be evaluated directly.'}`

## 5. Cross-File Checks

### Zero-Child Counts (Raw `lead_id` vs Deduped Entity)
- **zero_activities**: 33 raw leads (12.74%) | 32 deduped entities (12.85%)
- **zero_opportunities**: 160 raw leads (61.78%) | 150 deduped entities (60.24%)
- **zero_orders**: 197 raw leads (76.06%) | 187 deduped entities (75.1%)
- **zero_tickets**: 209 raw leads (80.69%) | 199 deduped entities (79.92%)
- **Customers with orders but no lead record**: 2 order rows / 2 distinct IDs — examples: `['L7771', 'L7772']`
- **Contract expirations (vs `2026-11-16`)**: expired=22, <=30d=7, <=60d=12, <=90d=12
- **Open High-sev ticket + contract ending <=90d**: raw_lead_id=3 (`['L0123', 'L0139', 'L0175']`), deduped_entity=3 (`['L0123', 'L0139', 'L0175']`)

### Activity Type Frequencies
- `web_visit`: 364 (37.8%) across 181 distinct raw leads
- `email_open`: 201 (20.87%) across 109 distinct raw leads
- `form_submit`: 132 (13.71%) across 80 distinct raw leads
- `call`: 114 (11.84%) across 79 distinct raw leads
- `meeting`: 97 (10.07%) across 89 distinct raw leads
- `demo_request`: 55 (5.71%) across 53 distinct raw leads

### Cross-Table Status Alignment
- **closed_won_opp_leads_without_order**: `[]`
- **closed_won_opp_leads_without_order_count**: `0`
- **order_leads_without_closed_won_opp_count**: `0`
- **order_leads_without_closed_won_opp_examples**: `[]`
- **converted_status_leads_without_order_count**: `2`
- **converted_status_leads_without_order_examples**: `['L9003', 'L9006']`
- **order_leads_not_marked_converted_count**: `0`
- **order_leads_not_marked_converted_examples**: `[]`

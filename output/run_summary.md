# CRM Lifecycle ETL — Run Summary (`--as-of 2026-11-16`)

## 1. Stage Row Counts (`run_log`)

| Stage | Rows In | Rows Out | Rows Rejected | Status |
|---|---:|---:|---:|---|
| `extract_leads` | 259 | 259 | 0 | SUCCESS |
| `extract_activities` | 963 | 963 | 0 | SUCCESS |
| `extract_opportunities` | 99 | 99 | 0 | SUCCESS |
| `extract_orders` | 68 | 68 | 0 | SUCCESS |
| `extract_tickets` | 82 | 82 | 0 | SUCCESS |
| `clean_leads` | 259 | 250 | 9 | SUCCESS |
| `clean_activities` | 963 | 959 | 4 | SUCCESS |
| `clean_opportunities` | 99 | 99 | 0 | SUCCESS |
| `clean_orders` | 68 | 68 | 0 | SUCCESS |
| `clean_tickets` | 82 | 82 | 0 | SUCCESS |
| `dedupe_leads` | 250 | 240 | 10 | SUCCESS |
| `repoint_activities` | 959 | 942 | 17 | SUCCESS |
| `repoint_opportunities` | 99 | 99 | 0 | SUCCESS |
| `repoint_orders` | 68 | 66 | 2 | SUCCESS |
| `repoint_tickets` | 82 | 81 | 1 | SUCCESS |
| `score_leads` | 240 | 240 | 0 | SUCCESS |
| `classify_leads` | 240 | 240 | 0 | SUCCESS |
| `load_warehouse` | 240 | 240 | 33 | SUCCESS |

## 2. Rejects by Reason Code

| Reason Code | Count |
|---|---:|
| `ORPHAN_ACTIVITY` | 11 |
| `DUPLICATE_ACTIVITY` | 6 |
| `MISSING_EMAIL_ANON` | 5 |
| `FUTURE_ACTIVITY_DATE` | 4 |
| `INVALID_EMAIL` | 4 |
| `ORPHAN_ORDER` | 2 |
| `ORPHAN_TICKET` | 1 |
| **Total** | **33** |

### Cost of Dirty Data (`dq_impact.csv`)

| Reason Code | Source File | Rejects | Leads Affected | Activities Lost | Orders Affected | Order USD | High-Sev Open Tickets | Impact Summary |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `ORPHAN_ORDER` | `orders.csv` | 2 | 0 | 0 | 2 | $18,000 | 0 | $18,000 USD across 2 unlinked orders (O00067, O00068) |
| `ORPHAN_TICKET` | `tickets.csv` | 1 | 0 | 0 | 0 | $0 | 1 | 1 High-severity open ticket unrouted (T00082) |
| `ORPHAN_ACTIVITY` | `activities.csv` | 11 | 0 | 11 | 0 | $0 | 0 | 11 activity touchpoints excluded from scoring |
| `DUPLICATE_ACTIVITY` | `activities.csv` | 6 | 0 | 0 | 0 | $0 | 0 | 6 duplicate activity copies removed (0 unique signals lost) |
| `MISSING_EMAIL_ANON` | `leads.csv` | 5 | 5 | 0 | 0 | $0 | 0 | 5 unusable lead records quarantined (L8000, L8001, L8002, L8003) |
| `FUTURE_ACTIVITY_DATE` | `activities.csv` | 4 | 0 | 4 | 0 | $0 | 0 | 4 activity touchpoints excluded from scoring |
| `INVALID_EMAIL` | `leads.csv` | 4 | 4 | 0 | 0 | $0 | 0 | 4 unusable lead records quarantined (L8500, L8501, L8502, L8503) |

## 3. Leads per Lifecycle Stage

| Stage | Lead Count |
|---|---:|
| `Subscriber` | 70 |
| `SQL` | 54 |
| `Opportunity` | 23 |
| `Lost` | 18 |
| `Customer_Active` | 16 |
| `Customer_Lapsed` | 15 |
| `Customer_Onboarding` | 15 |
| `Dormant` | 10 |
| `Customer_Renewal_Window` | 9 |
| `Customer_Service_Risk` | 7 |
| `MQL` | 3 |

## 4. Leads per Team x Priority

| Team | Priority | Lead Count |
|---|---|---:|
| Account Management | `P3` | 16 |
| Customer Success (Onboarding) | `P2` | 15 |
| Enterprise Sales | `P1` | 37 |
| Inside Sales | `P2` | 43 |
| Marketing Nurture | `P4` | 70 |
| Reactivation | `P3` | 10 |
| Renewals | `P1` | 5 |
| Renewals | `P2` | 4 |
| Service | `P1` | 7 |
| Suppression / Archive | `P4` | 18 |
| Win-back | `P2` | 15 |

## 5. Duplicate Clusters Merged (10 duplicate clusters, 10 rows merged)

| Survivor `lead_id` | Merged `raw_lead_id` | Match Key | Conflict? |
|---|---|---|---|
| `L0027` | `L9004` | `email` | False |
| `L0064` | `L9003` | `email` | False |
| `L0084` | `L9005` | `email` | False |
| `L0150` | `L9007` | `email` | False |
| `L0189` | `L9002` | `email` | False |
| `L9000` | `L0097` | `email` | False |
| `L9001` | `L0134` | `email` | False |
| `L9006` | `L0133` | `email` | False |
| `L9008` | `L0050` | `email` | False |
| `L9009` | `L0211` | `email` | False |

## 6. Sample Decision Traces (5 Seeded Random Leads, `seed=42`)

### `L0168` -> `Customer_Active` (`Account Management`, `P3`, score=13, trust=90, priority_score=57.6, winner=`RULE_04_ACTIVE_CUSTOMER`)
- **Reason:** Active contract O00051 ends 2027-02-18 (94 days left); CLV $120,000.
- **Why Not:** Not Service: 0 open High tickets; Not Renewal_Window: 94d left vs 90d window.

| Order | Rule ID | Matched | Facts |
|---:|---|---|---|
| 1 | `RULE_01_SERVICE_ESCALATION` | False | `{"days_to_renewal": 94, "open_high_ticket_count": 0, "order_count": 1, "top_ticket_age_days": null, "top_ticket_id": null, "top_ticket_status": null}` |
| 2 | `RULE_02_RENEWAL_WINDOW` | False | `{"clv_usd": 120000.0, "contract_end_date": "2027-02-18", "days_to_renewal": 94, "latest_order_id": "O00051", "order_count": 1, "renewal_window_days": 90}` |
| 3 | `RULE_03_ONBOARDING` | False | `{"days_since_latest_order": 271, "days_to_renewal": 94, "latest_order_id": "O00051", "onboarding_days": 30, "order_count": 1}` |
| 4 | `RULE_04_ACTIVE_CUSTOMER` | True | `{"clv_usd": 120000.0, "days_since_latest_order": 271, "days_to_renewal": 94, "order_count": 1}` |
| 5 | `RULE_05_CHURNED_WINBACK` | False | `{"clv_usd": 120000.0, "contract_end_date": "2027-02-18", "days_expired": null, "latest_order_id": "O00051", "order_count": 1}` |
| 6 | `RULE_06_OPPORTUNITY_ENTERPRISE` | False | `{"company_size": 80, "enterprise_cutoff": 250, "enterprise_deal_cutoff": 50000.0, "max_open_opp_amount": 0.0, "open_opp_count": 0, "order_count": 1, "top_opp_id": null, "top_opp_stage": null}` |
| 7 | `RULE_07_OPPORTUNITY_INSIDE` | False | `{"company_size": 80, "max_open_opp_amount": 0.0, "open_opp_count": 0, "order_count": 1, "top_opp_id": null, "top_opp_stage": null}` |
| 8 | `RULE_08_LOST_OR_DISQUALIFIED` | False | `{"has_closed_lost_opp": false, "lead_status": "Converted", "score": 13}` |
| 9 | `RULE_09_SQL_ENTERPRISE` | False | `{"company_size": 80, "enterprise_cutoff": 250, "lead_status": "Converted", "score": 13, "sql_threshold": 60}` |
| 10 | `RULE_10_SQL_INSIDE` | False | `{"company_size": 80, "lead_status": "Converted", "score": 13, "sql_threshold": 60}` |
| 11 | `RULE_11_DORMANT` | False | `{"activity_count": 3, "days_since_last_activity": 64, "dormant_after_days": 90, "score": 13}` |
| 12 | `RULE_12_MQL` | False | `{"days_since_last_activity": 64, "mql_threshold": 20, "score": 13}` |
| 13 | `RULE_13_SUBSCRIBER` | False | `{"activity_count": 3, "days_since_last_activity": 64, "lead_status": "Converted", "mql_threshold": 20, "score": 13}` |
| 14 | `RULE_14_NEEDS_REVIEW` | True | `{"lead_status": "Converted", "open_opp_count": 0, "order_count": 1, "score": 13}` |

### `L0029` -> `Customer_Lapsed` (`Win-back`, `P2`, score=20, trust=85, priority_score=70.5, winner=`RULE_05_CHURNED_WINBACK`)
- **Reason:** Contract O00008 expired on 2026-04-06 (224 days ago); prior CLV $120,000.
- **Why Not:** Not Service: 0 open High-severity tickets.

| Order | Rule ID | Matched | Facts |
|---:|---|---|---|
| 1 | `RULE_01_SERVICE_ESCALATION` | False | `{"days_to_renewal": -224, "open_high_ticket_count": 0, "order_count": 1, "top_ticket_age_days": null, "top_ticket_id": null, "top_ticket_status": null}` |
| 2 | `RULE_02_RENEWAL_WINDOW` | False | `{"clv_usd": 120000.0, "contract_end_date": "2026-04-06", "days_to_renewal": -224, "latest_order_id": "O00008", "order_count": 1, "renewal_window_days": 90}` |
| 3 | `RULE_03_ONBOARDING` | False | `{"days_since_latest_order": 589, "days_to_renewal": -224, "latest_order_id": "O00008", "onboarding_days": 30, "order_count": 1}` |
| 4 | `RULE_04_ACTIVE_CUSTOMER` | False | `{"clv_usd": 120000.0, "days_since_latest_order": 589, "days_to_renewal": -224, "order_count": 1}` |
| 5 | `RULE_05_CHURNED_WINBACK` | True | `{"clv_usd": 120000.0, "contract_end_date": "2026-04-06", "days_expired": 224, "latest_order_id": "O00008", "order_count": 1}` |
| 6 | `RULE_06_OPPORTUNITY_ENTERPRISE` | False | `{"company_size": 12, "enterprise_cutoff": 250, "enterprise_deal_cutoff": 50000.0, "max_open_opp_amount": 0.0, "open_opp_count": 0, "order_count": 1, "top_opp_id": null, "top_opp_stage": null}` |
| 7 | `RULE_07_OPPORTUNITY_INSIDE` | False | `{"company_size": 12, "max_open_opp_amount": 0.0, "open_opp_count": 0, "order_count": 1, "top_opp_id": null, "top_opp_stage": null}` |
| 8 | `RULE_08_LOST_OR_DISQUALIFIED` | False | `{"has_closed_lost_opp": false, "lead_status": "Converted", "score": 20}` |
| 9 | `RULE_09_SQL_ENTERPRISE` | False | `{"company_size": 12, "enterprise_cutoff": 250, "lead_status": "Converted", "score": 20, "sql_threshold": 60}` |
| 10 | `RULE_10_SQL_INSIDE` | False | `{"company_size": 12, "lead_status": "Converted", "score": 20, "sql_threshold": 60}` |
| 11 | `RULE_11_DORMANT` | False | `{"activity_count": 4, "days_since_last_activity": 57, "dormant_after_days": 90, "score": 20}` |
| 12 | `RULE_12_MQL` | False | `{"days_since_last_activity": 57, "mql_threshold": 20, "score": 20}` |
| 13 | `RULE_13_SUBSCRIBER` | False | `{"activity_count": 4, "days_since_last_activity": 57, "lead_status": "Converted", "mql_threshold": 20, "score": 20}` |
| 14 | `RULE_14_NEEDS_REVIEW` | True | `{"lead_status": "Converted", "open_opp_count": 0, "order_count": 1, "score": 20}` |

### `L0007` -> `Dormant` (`Reactivation`, `P3`, score=3, trust=85, priority_score=55.1, winner=`RULE_11_DORMANT`)
- **Reason:** Dormant: last activity 257d ago (> 90d), score 3/100.
- **Why Not:** Not SQL (score 3 vs 60); inactive 257d (> 90d dormant limit).

| Order | Rule ID | Matched | Facts |
|---:|---|---|---|
| 1 | `RULE_01_SERVICE_ESCALATION` | False | `{"days_to_renewal": null, "open_high_ticket_count": 0, "order_count": 0, "top_ticket_age_days": null, "top_ticket_id": null, "top_ticket_status": null}` |
| 2 | `RULE_02_RENEWAL_WINDOW` | False | `{"clv_usd": 0, "contract_end_date": null, "days_to_renewal": null, "latest_order_id": null, "order_count": 0, "renewal_window_days": 90}` |
| 3 | `RULE_03_ONBOARDING` | False | `{"days_since_latest_order": null, "days_to_renewal": null, "latest_order_id": null, "onboarding_days": 30, "order_count": 0}` |
| 4 | `RULE_04_ACTIVE_CUSTOMER` | False | `{"clv_usd": 0, "days_since_latest_order": null, "days_to_renewal": null, "order_count": 0}` |
| 5 | `RULE_05_CHURNED_WINBACK` | False | `{"clv_usd": 0, "contract_end_date": null, "days_expired": null, "latest_order_id": null, "order_count": 0}` |
| 6 | `RULE_06_OPPORTUNITY_ENTERPRISE` | False | `{"company_size": 3000, "enterprise_cutoff": 250, "enterprise_deal_cutoff": 50000.0, "max_open_opp_amount": 0.0, "open_opp_count": 0, "order_count": 0, "top_opp_id": null, "top_opp_stage": null}` |
| 7 | `RULE_07_OPPORTUNITY_INSIDE` | False | `{"company_size": 3000, "max_open_opp_amount": 0.0, "open_opp_count": 0, "order_count": 0, "top_opp_id": null, "top_opp_stage": null}` |
| 8 | `RULE_08_LOST_OR_DISQUALIFIED` | False | `{"has_closed_lost_opp": false, "lead_status": "New", "score": 3}` |
| 9 | `RULE_09_SQL_ENTERPRISE` | False | `{"company_size": 3000, "enterprise_cutoff": 250, "lead_status": "New", "score": 3, "sql_threshold": 60}` |
| 10 | `RULE_10_SQL_INSIDE` | False | `{"company_size": 3000, "lead_status": "New", "score": 3, "sql_threshold": 60}` |
| 11 | `RULE_11_DORMANT` | True | `{"activity_count": 2, "days_since_last_activity": 257, "dormant_after_days": 90, "score": 3}` |
| 12 | `RULE_12_MQL` | False | `{"days_since_last_activity": 257, "mql_threshold": 20, "score": 3}` |
| 13 | `RULE_13_SUBSCRIBER` | False | `{"activity_count": 2, "days_since_last_activity": 257, "lead_status": "New", "mql_threshold": 20, "score": 3}` |
| 14 | `RULE_14_NEEDS_REVIEW` | True | `{"lead_status": "New", "open_opp_count": 0, "order_count": 0, "score": 3}` |

### `L0194` -> `Dormant` (`Reactivation`, `P3`, score=2, trust=95, priority_score=29.9, winner=`RULE_11_DORMANT`)
- **Reason:** Dormant: last activity 136d ago (> 90d), score 2/100.
- **Why Not:** Not SQL (score 2 vs 60); inactive 136d (> 90d dormant limit).

| Order | Rule ID | Matched | Facts |
|---:|---|---|---|
| 1 | `RULE_01_SERVICE_ESCALATION` | False | `{"days_to_renewal": null, "open_high_ticket_count": 0, "order_count": 0, "top_ticket_age_days": null, "top_ticket_id": null, "top_ticket_status": null}` |
| 2 | `RULE_02_RENEWAL_WINDOW` | False | `{"clv_usd": 0, "contract_end_date": null, "days_to_renewal": null, "latest_order_id": null, "order_count": 0, "renewal_window_days": 90}` |
| 3 | `RULE_03_ONBOARDING` | False | `{"days_since_latest_order": null, "days_to_renewal": null, "latest_order_id": null, "onboarding_days": 30, "order_count": 0}` |
| 4 | `RULE_04_ACTIVE_CUSTOMER` | False | `{"clv_usd": 0, "days_since_latest_order": null, "days_to_renewal": null, "order_count": 0}` |
| 5 | `RULE_05_CHURNED_WINBACK` | False | `{"clv_usd": 0, "contract_end_date": null, "days_expired": null, "latest_order_id": null, "order_count": 0}` |
| 6 | `RULE_06_OPPORTUNITY_ENTERPRISE` | False | `{"company_size": 400, "enterprise_cutoff": 250, "enterprise_deal_cutoff": 50000.0, "max_open_opp_amount": 0.0, "open_opp_count": 0, "order_count": 0, "top_opp_id": null, "top_opp_stage": null}` |
| 7 | `RULE_07_OPPORTUNITY_INSIDE` | False | `{"company_size": 400, "max_open_opp_amount": 0.0, "open_opp_count": 0, "order_count": 0, "top_opp_id": null, "top_opp_stage": null}` |
| 8 | `RULE_08_LOST_OR_DISQUALIFIED` | False | `{"has_closed_lost_opp": false, "lead_status": "New", "score": 2}` |
| 9 | `RULE_09_SQL_ENTERPRISE` | False | `{"company_size": 400, "enterprise_cutoff": 250, "lead_status": "New", "score": 2, "sql_threshold": 60}` |
| 10 | `RULE_10_SQL_INSIDE` | False | `{"company_size": 400, "lead_status": "New", "score": 2, "sql_threshold": 60}` |
| 11 | `RULE_11_DORMANT` | True | `{"activity_count": 2, "days_since_last_activity": 136, "dormant_after_days": 90, "score": 2}` |
| 12 | `RULE_12_MQL` | False | `{"days_since_last_activity": 136, "mql_threshold": 20, "score": 2}` |
| 13 | `RULE_13_SUBSCRIBER` | False | `{"activity_count": 2, "days_since_last_activity": 136, "lead_status": "New", "mql_threshold": 20, "score": 2}` |
| 14 | `RULE_14_NEEDS_REVIEW` | True | `{"lead_status": "New", "open_opp_count": 0, "order_count": 0, "score": 2}` |

### `L0072` -> `Lost` (`Suppression / Archive`, `P4`, score=6, trust=80, priority_score=15.6, winner=`RULE_08_LOST_OR_DISQUALIFIED`)
- **Reason:** Lost: lead_status=Lost, closed_lost_opp=False, score=6/100.
- **Why Not:** Not Opportunity: 0 open opportunities; suppressed by Lost/Disqualified status.

| Order | Rule ID | Matched | Facts |
|---:|---|---|---|
| 1 | `RULE_01_SERVICE_ESCALATION` | False | `{"days_to_renewal": null, "open_high_ticket_count": 0, "order_count": 0, "top_ticket_age_days": null, "top_ticket_id": null, "top_ticket_status": null}` |
| 2 | `RULE_02_RENEWAL_WINDOW` | False | `{"clv_usd": 0, "contract_end_date": null, "days_to_renewal": null, "latest_order_id": null, "order_count": 0, "renewal_window_days": 90}` |
| 3 | `RULE_03_ONBOARDING` | False | `{"days_since_latest_order": null, "days_to_renewal": null, "latest_order_id": null, "onboarding_days": 30, "order_count": 0}` |
| 4 | `RULE_04_ACTIVE_CUSTOMER` | False | `{"clv_usd": 0, "days_since_latest_order": null, "days_to_renewal": null, "order_count": 0}` |
| 5 | `RULE_05_CHURNED_WINBACK` | False | `{"clv_usd": 0, "contract_end_date": null, "days_expired": null, "latest_order_id": null, "order_count": 0}` |
| 6 | `RULE_06_OPPORTUNITY_ENTERPRISE` | False | `{"company_size": 40, "enterprise_cutoff": 250, "enterprise_deal_cutoff": 50000.0, "max_open_opp_amount": 0.0, "open_opp_count": 0, "order_count": 0, "top_opp_id": null, "top_opp_stage": null}` |
| 7 | `RULE_07_OPPORTUNITY_INSIDE` | False | `{"company_size": 40, "max_open_opp_amount": 0.0, "open_opp_count": 0, "order_count": 0, "top_opp_id": null, "top_opp_stage": null}` |
| 8 | `RULE_08_LOST_OR_DISQUALIFIED` | True | `{"has_closed_lost_opp": false, "lead_status": "Lost", "score": 6}` |
| 9 | `RULE_09_SQL_ENTERPRISE` | False | `{"company_size": 40, "enterprise_cutoff": 250, "lead_status": "Lost", "score": 6, "sql_threshold": 60}` |
| 10 | `RULE_10_SQL_INSIDE` | False | `{"company_size": 40, "lead_status": "Lost", "score": 6, "sql_threshold": 60}` |
| 11 | `RULE_11_DORMANT` | False | `{"activity_count": 2, "days_since_last_activity": 145, "dormant_after_days": 90, "score": 6}` |
| 12 | `RULE_12_MQL` | False | `{"days_since_last_activity": 145, "mql_threshold": 20, "score": 6}` |
| 13 | `RULE_13_SUBSCRIBER` | False | `{"activity_count": 2, "days_since_last_activity": 145, "lead_status": "Lost", "mql_threshold": 20, "score": 6}` |
| 14 | `RULE_14_NEEDS_REVIEW` | True | `{"lead_status": "Lost", "open_opp_count": 0, "order_count": 0, "score": 6}` |

## 7. Idempotency Proof (Run 1 vs Run 2)

### DuckDB Table Row Counts (Identical Across Run 1 and Run 2)
| Table | Row Count |
|---|---:|
| `clean_activities` | 942 |
| `clean_leads` | 240 |
| `clean_opportunities` | 99 |
| `clean_orders` | 66 |
| `clean_tickets` | 81 |
| `lead_decision_trace` | 3360 |
| `lead_id_map` | 250 |
| `lead_lifecycle` | 240 |
| `lead_lifecycle_snapshot` | 240 |
| `lead_score` | 240 |
| `rejects` | 33 |
| `rule_change_impact` | 9 |
| `run_health` | 25 |
| `run_log` | 18 |
| `stg_activities` | 963 |
| `stg_leads` | 259 |
| `stg_opportunities` | 99 |
| `stg_orders` | 68 |
| `stg_tickets` | 82 |

### Output CSV SHA-256 Checksums (Identical Across Run 1 and Run 2)
| File | SHA-256 |
|---|---|
| `queues/account_management.csv` | `9823951f4ceadb8d335417959adc37961c82a24c6e1cd8154d1f2103cb5181cf` |
| `queues/customer_success_onboarding.csv` | `ac860389b344496f86d28a0ae28c6ec3ce938db8a121113edea1ac396ba8bfa5` |
| `queues/enterprise_sales.csv` | `2d318d943337b408032930c692880c77e6d2ca79ece1750d9425ea3a1d5b7b80` |
| `queues/inside_sales.csv` | `246dfca8b5307d07dc9864360ba740b8085d750c082340154c2914cebe97f820` |
| `queues/marketing_nurture.csv` | `9b0c527dc017c29e57b056d67a8cd7f67f7454f7d5974a6e9988a04943b23988` |
| `queues/reactivation.csv` | `d1e7bd2fc05a55ae3dfc649dbc2196d3c3a4081f112f57de46cf3f68ef2a4b52` |
| `queues/renewals.csv` | `3d7114a30d15f9af7c0ef3d31ec46665a4f3633dd691848ed314f2da8509b1cd` |
| `queues/revops_manual_review.csv` | `db9b9f808ae99663a3784b84aa9e7d86efe67f4e8fff12739925efd84fc2a2df` |
| `queues/service.csv` | `2c53b38bcf57447df4489b81137225a9a49f4ec26be18d60c49f0ac9d5661028` |
| `queues/suppression_archive.csv` | `530a2dd107cdd43643cf8575b12262b65fea3c39d1b278923bf7a237249c5b2e` |
| `queues/win_back.csv` | `8a7bd2d80ee8c6732979059c74df13128002112bf7bba4d30a79951447c02324` |
| `rejects.csv` | `40571de68a0d28dd5259a78f7edd7eb5735ce7accfade1c8eeed22dd9da72929` |
| `rule_change_impact.csv` | `15c92619aeeb6b3322b9756804ff956a0bbe4337e1b25945b39ff37feb25689d` |

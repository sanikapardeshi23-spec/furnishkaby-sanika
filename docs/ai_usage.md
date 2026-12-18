# AI Usage & Verification Statement

- **AI Tools Used:** Google Antigravity (Gemini coding assistant) assisted with boilerplate scaffolding, SQL formatting, unit-test generation, and documentation drafting.
- **What I Verified Myself:**
  - Inspected raw CSV anomalies directly via [src/profile_data.py](../src/profile_data.py) and [profiling/data_profile.md](../profiling/data_profile.md) (including `.example.com` synthetic domains, `52.94%` backdated orders, `4` renewed multi-order customers, `L9000`–`L9009` duplicates, and `L7771`–`L7773` orphans).
  - Cross-checked all `5` DuckDB Part C SQL queries against independent pandas calculations in [tests/test_analytics.py](../tests/test_analytics.py).
  - Verified idempotency (`run_20261116_v1.0_b8f48d7288`), clean-checkout execution, `v1.0 -> v1.1` simulation (`9` `SQL -> MQL` moves with `v1.0` history preserved), offline Control Room security (zero external URLs, XSS escaping), and all `46` automated `pytest` cases.
- **Ownership:** I reviewed every rule, threshold, SQL query, and Python module, and I can explain every design decision and line of code in the follow-up interview.

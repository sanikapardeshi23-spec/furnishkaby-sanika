"""Tests for Step 2b next_step derivation from decision trace (src/next_step.py)."""

import json
from datetime import date, timedelta
from pathlib import Path

from src.config import load_rules
from src.next_step import build_next_step
from src.rules import build_fact_bundle, classify_lead

AS_OF = date(2026, 11, 16)


def _rules():
    root = Path(__file__).resolve().parent.parent
    return load_rules(root / "config" / "rules.yaml")


def _trace_next_step(**kwargs) -> tuple[dict, str]:
    rules = _rules()
    lead = {
        "lead_id": "L1",
        "lead_status": kwargs.get("lead_status", "New"),
        "company_size": kwargs.get("company_size", 100),
        "trust_score": 100,
    }
    score_rec = {
        "score": kwargs.get("score", 0),
        "activity_count": kwargs.get("activity_count", 0),
        "last_activity_date": kwargs.get("last_activity_date"),
    }
    bundle = build_fact_bundle(
        lead=lead,
        score_rec=score_rec,
        opportunities=kwargs.get("opps", []),
        orders=kwargs.get("orders", []),
        tickets=kwargs.get("tickets", []),
        as_of=AS_OF,
        rules=rules,
    )
    lc, trace = classify_lead(bundle)
    return lc, build_next_step(lc["rule_id"], trace, rules)


def test_next_step_score_and_date_boundaries():
    # MQL at score 54 -> Needs +6 score to reach SQL
    lc_mql, ns_mql = _trace_next_step(score=54, activity_count=3, last_activity_date=AS_OF - timedelta(days=5))
    assert lc_mql["stage"] == "MQL"
    assert ns_mql == "Needs +6 score to reach SQL"

    # Subscriber at score 19 -> Needs +1 score to reach MQL
    lc_sub, ns_sub = _trace_next_step(score=19, activity_count=2, last_activity_date=AS_OF - timedelta(days=5))
    assert lc_sub["stage"] == "Subscriber"
    assert ns_sub == "Needs +1 score to reach MQL"

    # Active customer at day 94 -> Renewal window opens in 4 days; day 91 -> 1 day
    _, ns94 = _trace_next_step(
        orders=[{"order_id": "O1", "order_date": date(2026, 2, 18), "amount_usd": 12000.0, "contract_end_date": AS_OF + timedelta(days=94)}]
    )
    _, ns91 = _trace_next_step(
        orders=[{"order_id": "O2", "order_date": date(2026, 2, 15), "amount_usd": 12000.0, "contract_end_date": AS_OF + timedelta(days=91)}]
    )
    assert ns94 == "Renewal window opens in 4 days"
    assert ns91 == "Renewal window opens in 1 day"

    # Onboarding day 30 -> Moves to Account Management in 1 day
    _, ns_onb = _trace_next_step(
        orders=[{"order_id": "O3", "order_date": AS_OF - timedelta(days=30), "amount_usd": 12000.0, "contract_end_date": AS_OF + timedelta(days=335)}]
    )
    assert ns_onb == "Moves to Account Management in 1 day"

    # Renewal expiring today (day 0)
    _, ns_ren0 = _trace_next_step(
        orders=[{"order_id": "O4", "order_date": date(2025, 11, 16), "amount_usd": 12000.0, "contract_end_date": AS_OF}]
    )
    assert ns_ren0 == "Contract O4 expires today; close renewal"


def test_next_step_terminal_and_no_next_step_leads():
    _, ns_disq = _trace_next_step(lead_status="Disqualified", score=0)
    _, ns_lost = _trace_next_step(lead_status="Lost", score=0)
    _, ns_rev = _trace_next_step(lead_status="Converted", score=0)
    assert ns_disq == "No automated next step (Disqualified)"
    assert ns_lost == "No automated next step (Lost / Closed Lost)"
    assert ns_rev == "Manual RevOps audit required (no automated next step)"

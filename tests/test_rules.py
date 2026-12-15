"""Unit tests for Step 6 lifecycle routing, precedence, and boundaries (src/rules.py)."""

import json
from datetime import date, timedelta
from pathlib import Path

from src.config import load_rules
from src.rules import build_fact_bundle, classify_lead

AS_OF = date(2026, 11, 16)


def _rules():
    root = Path(__file__).resolve().parent.parent
    return load_rules(root / "config" / "rules.yaml")


def _classify(
    *,
    lead_status: str = "New",
    company_size: int | None = 100,
    score: int = 0,
    activity_count: int = 0,
    last_activity_date: date | None = None,
    opps: list | None = None,
    orders: list | None = None,
    tickets: list | None = None,
):
    rules = _rules()
    lead = {
        "lead_id": "L0001",
        "lead_status": lead_status,
        "company_size": company_size,
        "trust_score": 100,
    }
    score_rec = {
        "score": score,
        "activity_count": activity_count,
        "last_activity_date": last_activity_date,
    }
    bundle = build_fact_bundle(
        lead=lead,
        score_rec=score_rec,
        opportunities=opps or [],
        orders=orders or [],
        tickets=tickets or [],
        as_of=AS_OF,
        rules=rules,
    )
    lc, trace = classify_lead(bundle)
    return lc, trace, json.loads(lc["secondary_flags"])


def test_rt01_service_outranks_renewal():
    lc, trace, flags = _classify(
        orders=[{"order_id": "O1", "order_date": date(2025, 12, 6), "amount_usd": 60000.0, "contract_end_date": AS_OF + timedelta(days=20)}],
        tickets=[{"ticket_id": "T1", "opened_date": AS_OF - timedelta(days=3), "status": "Open", "severity": "High"}],
    )
    assert lc["stage"] == "Customer_Service_Risk"
    assert lc["team"] == "Service"
    assert lc["priority"] == "P1"
    assert "RENEWAL_WINDOW_30D" in flags
    assert "T1" in lc["reason"]
    assert len(trace) == 14


def test_rt02_rt03_rt04_renewal_boundaries():
    # Day 90 -> Renewal Window (P2)
    lc90, _, _ = _classify(
        orders=[{"order_id": "O1", "order_date": date(2026, 2, 14), "amount_usd": 12000.0, "contract_end_date": AS_OF + timedelta(days=90)}]
    )
    assert lc90["stage"] == "Customer_Renewal_Window" and lc90["priority"] == "P2"

    # Day 91 -> Active Customer (P3)
    lc91, _, _ = _classify(
        orders=[{"order_id": "O1", "order_date": date(2026, 2, 15), "amount_usd": 12000.0, "contract_end_date": AS_OF + timedelta(days=91)}]
    )
    assert lc91["stage"] == "Customer_Active" and lc91["team"] == "Account Management"

    # Day 30 -> Renewal Window elevated to P1
    lc30, _, flags30 = _classify(
        orders=[{"order_id": "O1", "order_date": date(2025, 12, 16), "amount_usd": 12000.0, "contract_end_date": AS_OF + timedelta(days=30)}]
    )
    assert lc30["stage"] == "Customer_Renewal_Window" and lc30["priority"] == "P1"
    assert "RENEWAL_URGENT_30D" in flags30


def test_rt05_rt06_onboarding_and_open_opp_conflict():
    # Onboarding customer with open opp stays in Onboarding with flag
    lc, _, flags = _classify(
        orders=[{"order_id": "O1", "order_date": AS_OF - timedelta(days=15), "amount_usd": 24000.0, "contract_end_date": AS_OF + timedelta(days=350)}],
        opps=[{"opp_id": "P1", "stage": "Proposal", "amount_usd": 30000.0}],
    )
    assert lc["stage"] == "Customer_Onboarding"
    assert lc["team"] == "Customer Success (Onboarding)"
    assert "OPEN_OPPORTUNITY" in flags

    # Boundary day 30 vs day 31
    lc30, _, _ = _classify(
        orders=[{"order_id": "O1", "order_date": AS_OF - timedelta(days=30), "amount_usd": 24000.0, "contract_end_date": AS_OF + timedelta(days=335)}]
    )
    lc31, _, _ = _classify(
        orders=[{"order_id": "O1", "order_date": AS_OF - timedelta(days=31), "amount_usd": 24000.0, "contract_end_date": AS_OF + timedelta(days=334)}]
    )
    assert lc30["stage"] == "Customer_Onboarding"
    assert lc31["stage"] == "Customer_Active"


def test_rt07_rt08_rt09_winback_today_ticket_and_renewed():
    # Expired contract + open Low ticket -> Win-back
    lc7, _, flags7 = _classify(
        orders=[{"order_id": "O1", "order_date": date(2025, 10, 1), "amount_usd": 12000.0, "contract_end_date": date(2026, 10, 1)}],
        tickets=[{"ticket_id": "T2", "opened_date": AS_OF - timedelta(days=2), "status": "Pending", "severity": "Low"}],
    )
    assert lc7["stage"] == "Customer_Lapsed" and lc7["team"] == "Win-back"
    assert "OPEN_NON_HIGH_TICKET" in flags7

    # Ticket opened today
    lc8, _, _ = _classify(
        orders=[{"order_id": "O1", "order_date": date(2026, 5, 1), "amount_usd": 12000.0, "contract_end_date": date(2027, 5, 1)}],
        tickets=[{"ticket_id": "T3", "opened_date": AS_OF, "status": "Escalated", "severity": "High"}],
    )
    assert lc8["stage"] == "Customer_Service_Risk" and "0 days old" in lc8["reason"]

    # Expired prior order + active renewed order -> Active Customer
    lc9, _, flags9 = _classify(
        orders=[
            {"order_id": "O1", "order_date": date(2025, 7, 6), "amount_usd": 24000.0, "contract_end_date": date(2026, 7, 6)},
            {"order_id": "O2", "order_date": date(2026, 7, 6), "amount_usd": 24000.0, "contract_end_date": date(2027, 7, 6)},
        ]
    )
    assert lc9["stage"] == "Customer_Active"
    assert "HAS_EXPIRED_PRIOR_ORDER" in flags9


def test_rt10_to_rt18_non_customer_rules_and_boundaries():
    # Opportunity Enterprise vs Inside (250 vs 249, and fallback $50k)
    lc_ent, _, _ = _classify(company_size=250, opps=[{"opp_id": "P1", "stage": "Negotiation", "amount_usd": 20000.0}])
    lc_ins, _, _ = _classify(company_size=249, opps=[{"opp_id": "P2", "stage": "Negotiation", "amount_usd": 20000.0}])
    lc_fb, _, _ = _classify(company_size=None, opps=[{"opp_id": "P3", "stage": "Proposal", "amount_usd": 50000.0}])
    assert lc_ent["stage"] == "Opportunity" and lc_ent["team"] == "Enterprise Sales" and lc_ent["priority"] == "P1"
    assert lc_ins["stage"] == "Opportunity" and lc_ins["team"] == "Inside Sales" and lc_ins["priority"] == "P2"
    assert lc_fb["stage"] == "Opportunity" and lc_fb["team"] == "Enterprise Sales"

    # Lost suppresses high score
    lc_lost, _, flags_lost = _classify(lead_status="Disqualified", score=80)
    assert lc_lost["stage"] == "Lost" and lc_lost["team"] == "Suppression / Archive"
    assert "HIGH_HISTORICAL_SCORE" in flags_lost

    # SQL boundaries 59 vs 60 vs 61 (recent activity)
    lc59, _, _ = _classify(score=59, activity_count=3, last_activity_date=AS_OF - timedelta(days=5))
    lc60, _, _ = _classify(score=60, activity_count=3, last_activity_date=AS_OF - timedelta(days=5), company_size=250)
    lc61, _, _ = _classify(score=61, activity_count=3, last_activity_date=AS_OF - timedelta(days=5), company_size=100)
    assert lc59["stage"] == "MQL"
    assert lc60["stage"] == "SQL" and lc60["team"] == "Enterprise Sales"
    assert lc61["stage"] == "SQL" and lc61["team"] == "Inside Sales"

    # Dormant boundary 90d vs 91d
    lc90, _, _ = _classify(score=25, activity_count=1, last_activity_date=AS_OF - timedelta(days=90))
    lc91, _, flags91 = _classify(score=25, activity_count=1, last_activity_date=AS_OF - timedelta(days=91))
    assert lc90["stage"] == "MQL"
    assert lc91["stage"] == "Dormant" and lc91["team"] == "Reactivation"
    assert "STALE_MQL_SCORE" in flags91

    # MQL 19 vs 20
    lc19, _, _ = _classify(score=19, activity_count=2, last_activity_date=AS_OF - timedelta(days=10))
    lc20, _, _ = _classify(score=20, activity_count=2, last_activity_date=AS_OF - timedelta(days=10))
    assert lc19["stage"] == "Subscriber" and lc19["team"] == "Marketing Nurture"
    assert lc20["stage"] == "MQL" and lc20["team"] == "Inside Sales"

    # Subscriber with 0 activities & Needs_Review fallback
    lc_sub, _, _ = _classify(lead_status="New", score=0, activity_count=0)
    lc_rev, _, _ = _classify(lead_status="Converted", score=0, activity_count=0)
    assert lc_sub["stage"] == "Subscriber"
    assert lc_rev["stage"] == "Needs_Review" and lc_rev["team"] == "RevOps / Manual Review"

"""Unit tests for Step 3 deterministic per-team queue ranking (src/ranking.py)."""

from datetime import date
from pathlib import Path

import pandas as pd

from src.config import load_rules
from src.ranking import rank_queues

AS_OF = date(2026, 11, 16)


def _rules():
    root = Path(__file__).resolve().parent.parent
    return load_rules(root / "config" / "rules.yaml")


def test_rank_queues_dense_per_team_and_deterministic_tiebreak():
    rules = _rules()
    lifecycle = pd.DataFrame([
        {"lead_id": "L2", "stage": "SQL", "team": "Inside Sales", "priority": "P2", "score": 65, "priority_score": 0.0, "queue_rank": 0, "trust_score": 90, "rule_id": "RULE_10_SQL_INSIDE", "reason": "r", "why_not": None, "secondary_flags": "[]", "rules_version": "v1.0", "as_of_date": AS_OF},
        {"lead_id": "L1", "stage": "SQL", "team": "Inside Sales", "priority": "P2", "score": 65, "priority_score": 0.0, "queue_rank": 0, "trust_score": 90, "rule_id": "RULE_10_SQL_INSIDE", "reason": "r", "why_not": None, "secondary_flags": "[]", "rules_version": "v1.0", "as_of_date": AS_OF},
        {"lead_id": "L3", "stage": "Opportunity", "team": "Inside Sales", "priority": "P1", "score": 20, "priority_score": 0.0, "queue_rank": 0, "trust_score": 80, "rule_id": "RULE_07_OPPORTUNITY_INSIDE", "reason": "r", "why_not": None, "secondary_flags": "[]", "rules_version": "v1.0", "as_of_date": AS_OF},
        {"lead_id": "L4", "stage": "Subscriber", "team": "Marketing Nurture", "priority": "P4", "score": 5, "priority_score": 0.0, "queue_rank": 0, "trust_score": 100, "rule_id": "RULE_13_SUBSCRIBER", "reason": "r", "why_not": None, "secondary_flags": "[]", "rules_version": "v1.0", "as_of_date": AS_OF},
    ])
    clean_frames = {
        "leads": pd.DataFrame([
            {"lead_id": "L1", "company_size": 50},
            {"lead_id": "L2", "company_size": 50},
            {"lead_id": "L3", "company_size": 50},
            {"lead_id": "L4", "company_size": 50},
        ]),
        "orders": pd.DataFrame(columns=["lead_id", "amount_usd", "contract_end_date"]),
        "opportunities": pd.DataFrame(columns=["lead_id", "stage", "amount_usd"]),
        "tickets": pd.DataFrame(columns=["lead_id", "status"]),
    }
    trace_df = pd.DataFrame(columns=["lead_id", "rule_id", "rule_order", "facts_json"])

    ranked1 = rank_queues(lifecycle, clean_frames, trace_df, rules, AS_OF)
    ranked2 = rank_queues(lifecycle, clean_frames, trace_df, rules, AS_OF)
    assert ranked1.equals(ranked2)

    inside = ranked1[ranked1["team"] == "Inside Sales"].sort_values("queue_rank")
    assert inside["queue_rank"].tolist() == [1, 2, 3]
    # L3 is P1 -> rank 1; L1 and L2 tie on priority_score & value -> L1 before L2
    assert inside["lead_id"].tolist() == ["L3", "L1", "L2"]

    mkt = ranked1[ranked1["team"] == "Marketing Nurture"]
    assert mkt["queue_rank"].tolist() == [1]

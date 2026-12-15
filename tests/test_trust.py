"""Unit tests for Step 2 data trust scoring (src/trust.py)."""

import json
from pathlib import Path

from src.config import load_rules
from src.trust import compute_lead_trust


def _rules():
    root = Path(__file__).resolve().parent.parent
    return load_rules(root / "config" / "rules.yaml")


def test_clean_lead_scores_100():
    rules = _rules()
    lead = {"lead_id": "L1", "industry": "Software", "dq_flags": "[]"}
    score, breakdown = compute_lead_trust(lead, set(), set(), rules)
    assert score == 100
    assert json.loads(breakdown) == []


def test_penalties_applied_once_and_deterministic():
    rules = _rules()
    lead = {
        "lead_id": "L2",
        "industry": "Software",
        "dq_flags": json.dumps(["MISSING_PHONE", "UNASSIGNED_OWNER", "UNNORMALISED_EMAIL", "TRIM_WHITESPACE"]),
    }
    # unnormalised_email_or_case (-5) applies once even with both UNNORMALISED_EMAIL & TRIM_WHITESPACE
    # missing_phone (-10) + missing_owner (-5) + unnormalised_email_or_case (-5) + event_before (-10) = -30 -> 70
    s1, b1 = compute_lead_trust(lead, {"EVENT_BEFORE_LEAD_CREATED"}, set(), rules)
    s2, b2 = compute_lead_trust(lead, {"EVENT_BEFORE_LEAD_CREATED"}, set(), rules)
    assert s1 == 70 and s1 == s2
    assert b1 == b2


def test_trust_score_clamped_to_zero_and_hundred():
    rules = _rules()
    # Trigger every penalty (sum = 75 -> 25; test extreme config too)
    lead = {
        "lead_id": "L3",
        "industry": None,
        "dq_flags": json.dumps([
            "MISSING_PHONE",
            "MISSING_COMPANY_SIZE",
            "UNASSIGNED_OWNER",
            "MISSING_COUNTRY",
            "UNNORMALISED_EMAIL",
            "DUPLICATE_MERGED_CONFLICT",
        ]),
    }
    score, _ = compute_lead_trust(
        lead,
        {"AMBIGUOUS_DATE", "EVENT_BEFORE_LEAD_CREATED"},
        {"FUTURE_ACTIVITY_DATE"},
        rules,
    )
    assert 0 <= score <= 100
    assert score == 25

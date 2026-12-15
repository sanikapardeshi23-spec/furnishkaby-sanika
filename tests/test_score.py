"""Unit tests for Step 5 activity scoring (src/score.py)."""

import json
from datetime import date
from pathlib import Path

from src.config import load_rules
from src.score import get_recency_multiplier, score_single_lead

AS_OF = date(2026, 11, 16)


def _rules():
    root = Path(__file__).resolve().parent.parent
    return load_rules(root / "config" / "rules.yaml")


def test_recency_decay_buckets():
    rules = _rules()
    buckets = rules["recency_decay"]
    assert get_recency_multiplier(0, buckets) == 1.00
    assert get_recency_multiplier(30, buckets) == 1.00
    assert get_recency_multiplier(31, buckets) == 0.75
    assert get_recency_multiplier(60, buckets) == 0.75
    assert get_recency_multiplier(61, buckets) == 0.50
    assert get_recency_multiplier(90, buckets) == 0.50
    assert get_recency_multiplier(91, buckets) == 0.25


def test_activity_type_caps_and_total_cap():
    rules = _rules()
    # 10 recent web_visits = 50 raw points, capped at 25
    acts = [{"activity_type": "web_visit", "activity_date": date(2026, 11, 10)} for _ in range(10)]
    res = score_single_lead(acts, rules, AS_OF)
    assert res["score"] == 25
    breakdown = json.loads(res["score_breakdown_json"])
    assert breakdown["by_type"]["web_visit"]["raw_points"] == 50.0
    assert breakdown["by_type"]["web_visit"]["capped_points"] == 25.0


def test_future_activities_ignored():
    rules = _rules()
    acts = [
        {"activity_type": "demo_request", "activity_date": date(2026, 12, 1)},  # future -> ignored
        {"activity_type": "call", "activity_date": date(2026, 11, 10)},         # 20 * 1.0 = 20
    ]
    res = score_single_lead(acts, rules, AS_OF)
    assert res["score"] == 20
    assert res["activity_count"] == 1
    assert res["last_activity_date"] == date(2026, 11, 10)
    assert res["ignored_future_count"] == 1

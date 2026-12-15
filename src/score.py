"""Activity-based lead scoring module (Step 5).

Computes a deterministic, recency-decayed, per-type-capped score (0..100)
strictly from config/rules.yaml relative to --as-of (never system clock).
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pandas as pd

from src.logging_utils import RunTracker


def get_recency_multiplier(age_days: int, decay_buckets: list[dict[str, Any]]) -> float:
    """Return recency decay multiplier for a given activity age in days."""
    ordered = sorted(decay_buckets, key=lambda b: b["max_days"])
    for bucket in ordered:
        if age_days <= bucket["max_days"]:
            return float(bucket["multiplier"])
    return float(ordered[-1]["multiplier"])


def score_single_lead(
    activities: list[dict[str, Any]],
    rules: dict[str, Any],
    as_of: date,
) -> dict[str, Any]:
    """Compute score, valid activity count, last activity date, and breakdown."""
    weights: dict[str, float] = rules["activity_weights"]
    caps: dict[str, float] = rules["activity_type_caps"]
    decay_buckets: list[dict[str, Any]] = rules["recency_decay"]
    max_score = int(rules["max_lead_score"])

    raw_by_type: dict[str, float] = {}
    counts_by_type: dict[str, int] = {}
    valid_dates: list[date] = []
    ignored_future = 0

    for act in activities:
        act_dt: date = act["activity_date"]
        age_days = (as_of - act_dt).days
        if age_days < 0:
            ignored_future += 1
            continue

        act_type = act["activity_type"]
        weight = float(weights.get(act_type, 0.0))
        mult = get_recency_multiplier(age_days, decay_buckets)
        raw_by_type[act_type] = raw_by_type.get(act_type, 0.0) + (weight * mult)
        counts_by_type[act_type] = counts_by_type.get(act_type, 0) + 1
        valid_dates.append(act_dt)

    capped_by_type: dict[str, float] = {}
    for act_type in sorted(raw_by_type):
        cap = float(caps.get(act_type, max_score))
        capped_by_type[act_type] = round(min(raw_by_type[act_type], cap), 2)

    total_score = min(int(round(sum(capped_by_type.values()))), max_score)
    breakdown = {
        "by_type": {
            t: {
                "count": counts_by_type[t],
                "raw_points": round(raw_by_type[t], 2),
                "capped_points": capped_by_type[t],
            }
            for t in sorted(capped_by_type)
        },
        "ignored_future_activities": ignored_future,
    }
    return {
        "score": total_score,
        "activity_count": len(valid_dates),
        "last_activity_date": max(valid_dates) if valid_dates else None,
        "score_breakdown_json": json.dumps(breakdown, sort_keys=True),
        "ignored_future_count": ignored_future,
    }


def score_all_leads(
    leads_df: pd.DataFrame,
    activities_df: pd.DataFrame,
    rules: dict[str, Any],
    as_of: date,
    tracker: RunTracker | None = None,
) -> pd.DataFrame:
    """Compute lead_score table for every clean deduplicated lead."""
    cols = [
        "lead_id",
        "as_of_date",
        "rules_version",
        "score",
        "activity_count",
        "last_activity_date",
        "score_breakdown_json",
    ]
    if leads_df.empty:
        if tracker:
            tracker.log_stage("score_leads", 0, 0, 0)
        return pd.DataFrame(columns=cols)

    acts_by_lead: dict[str, list[dict[str, Any]]] = {}
    if not activities_df.empty:
        for rec in activities_df.to_dict(orient="records"):
            acts_by_lead.setdefault(rec["lead_id"], []).append(rec)

    rows: list[dict[str, Any]] = []
    for lead_id in sorted(leads_df["lead_id"].tolist()):
        res = score_single_lead(acts_by_lead.get(lead_id, []), rules, as_of)
        rows.append(
            {
                "lead_id": lead_id,
                "as_of_date": as_of,
                "rules_version": rules["rules_version"],
                "score": res["score"],
                "activity_count": res["activity_count"],
                "last_activity_date": res["last_activity_date"],
                "score_breakdown_json": res["score_breakdown_json"],
            }
        )

    score_df = pd.DataFrame(rows, columns=cols)
    if tracker:
        tracker.log_stage("score_leads", len(leads_df), len(score_df), 0)
    return score_df

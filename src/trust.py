"""Data trust score (0-100) computation per clean deduplicated lead (Step 2).

Starts at base_score (100) from config/rules.yaml and subtracts configured
penalties (each applied at most once per lead) for DQ flags, duplicate-merge
conflicts, missing key attributes, ambiguous/backdated child records, and
rejected child records linked to the lead. Clamped to [min_score, base_score].
"""

from __future__ import annotations

import json
import math
from typing import Any

import pandas as pd


def _collect_flags(raw_json: Any) -> set[str]:
    if not raw_json or (isinstance(raw_json, float) and math.isnan(raw_json)):
        return set()
    return set(json.loads(str(raw_json)))


def compute_lead_trust(
    lead_rec: dict[str, Any],
    child_flags: set[str],
    rejected_child_reasons: set[str],
    rules: dict[str, Any],
) -> tuple[int, str]:
    """Compute (trust_score, trust_breakdown_json) for one lead."""
    cfg = rules["trust_score"]
    base = int(cfg["base_score"])
    min_score = int(cfg["min_score"])
    penalties_cfg: dict[str, int] = cfg["penalties"]

    lead_flags = _collect_flags(lead_rec.get("dq_flags"))
    all_flags = lead_flags | child_flags

    triggered: list[tuple[str, bool]] = [
        (
            "missing_phone",
            ("MISSING_PHONE" in lead_flags) or ("INVALID_PHONE_PLACEHOLDER" in lead_flags),
        ),
        (
            "missing_company_size",
            "MISSING_COMPANY_SIZE" in lead_flags,
        ),
        (
            "missing_owner",
            "UNASSIGNED_OWNER" in lead_flags,
        ),
        (
            "missing_country_or_industry",
            ("MISSING_COUNTRY" in lead_flags) or (lead_rec.get("industry") is None) or bool(pd.isna(lead_rec.get("industry"))),
        ),
        (
            "unnormalised_email_or_case",
            bool(lead_flags & {"UNNORMALISED_EMAIL", "UNNORMALISED_COUNTRY", "UNNORMALISED_STATUS", "TRIM_WHITESPACE"}),
        ),
        (
            "ambiguous_slash_date",
            "AMBIGUOUS_DATE" in all_flags,
        ),
        (
            "duplicate_merged_conflict",
            "DUPLICATE_MERGED_CONFLICT" in lead_flags,
        ),
        (
            "event_before_lead_created",
            "EVENT_BEFORE_LEAD_CREATED" in all_flags,
        ),
        (
            "excluded_future_activity",
            bool(rejected_child_reasons & {"FUTURE_ACTIVITY_DATE", "DUPLICATE_ACTIVITY", "FUTURE_EVENT_DATE"}),
        ),
    ]

    score = base
    breakdown: list[dict[str, Any]] = []
    for penalty_key, is_hit in triggered:
        if is_hit and penalty_key in penalties_cfg:
            pts = int(penalties_cfg[penalty_key])
            score -= pts
            breakdown.append({"penalty": penalty_key, "delta": -pts})

    clamped = max(min_score, min(base, score))
    return clamped, json.dumps(breakdown)


def score_trust_all(
    clean_frames: dict[str, pd.DataFrame],
    lead_id_map: pd.DataFrame,
    rejects_df: pd.DataFrame,
    rules: dict[str, Any],
) -> pd.DataFrame:
    """Populate trust_score and trust_breakdown on clean_leads."""
    leads_df = clean_frames["leads"].copy()
    if leads_df.empty:
        return leads_df

    # Aggregate child dq_flags per survivor lead_id
    child_flags_by_lead: dict[str, set[str]] = {}
    for child_key in ("activities", "opportunities", "orders", "tickets"):
        cdf = clean_frames[child_key]
        if cdf.empty:
            continue
        for rec in cdf[["lead_id", "dq_flags"]].to_dict(orient="records"):
            child_flags_by_lead.setdefault(rec["lead_id"], set()).update(_collect_flags(rec["dq_flags"]))

    # Map rejected child records (via raw_record.lead_id -> survivor_lead_id) to parent lead
    id_lookup = dict(zip(lead_id_map["raw_lead_id"], lead_id_map["survivor_lead_id"])) if not lead_id_map.empty else {}
    rejected_by_lead: dict[str, set[str]] = {}
    if not rejects_df.empty:
        for rec in rejects_df[["source_file", "reason_code", "raw_record"]].to_dict(orient="records"):
            if rec["source_file"] == "leads.csv":
                continue
            raw_obj = json.loads(rec["raw_record"])
            raw_lid = raw_obj.get("lead_id")
            if raw_lid and raw_lid in id_lookup:
                surv_id = id_lookup[raw_lid]
                rejected_by_lead.setdefault(surv_id, set()).add(rec["reason_code"])

    scores: list[int] = []
    breakdowns: list[str] = []
    for rec in leads_df.to_dict(orient="records"):
        lid = rec["lead_id"]
        ts, tb = compute_lead_trust(
            rec,
            child_flags_by_lead.get(lid, set()),
            rejected_by_lead.get(lid, set()),
            rules,
        )
        scores.append(ts)
        breakdowns.append(tb)

    leads_df["trust_score"] = scores
    leads_df["trust_breakdown"] = breakdowns
    return leads_df

"""Deterministic per-team queue ranking and why-not summary (Step 3).

Computes composite priority_score = f(urgency, value, lead_score, trust) from
config/rules.yaml, breaks ties deterministically (priority tier ASC,
priority_score DESC, value_usd DESC, lead_id ASC), assigns dense queue_rank
1..N per team, and builds a short 'why_not' note for the closest higher rule missed.
"""

from __future__ import annotations

import json
import math
from datetime import date
from typing import Any

import pandas as pd

from src.next_step import build_next_step

PRIORITY_TIER_ORDER = {"P1": 1, "P2": 2, "P3": 3, "P4": 4}


def _safe_int(val: Any) -> int | None:
    if val is None or (isinstance(val, float) and math.isnan(val)) or bool(pd.isna(val)):
        return None
    return int(val)


def compute_priority_score(
    *,
    priority: str,
    lead_score: int,
    trust_score: int,
    value_usd: float,
    has_urgent_renewal: bool,
    has_escalated_ticket: bool,
    rules: dict[str, Any],
) -> float:
    """Compute composite 0..100 priority_score from rules.yaml weights."""
    qcfg = rules["queue_priority"]
    w = qcfg["weights"]
    tier_u = qcfg["priority_tier_urgency"]
    value_cap = float(qcfg["value_cap_usd"])

    u = float(tier_u.get(priority, 15))
    if has_urgent_renewal or has_escalated_ticket:
        u = min(100.0, u + 10.0)

    v = min(100.0, (100.0 * max(0.0, value_usd)) / value_cap) if value_cap > 0 else 0.0
    s = max(0.0, min(100.0, float(lead_score)))
    t = max(0.0, min(100.0, float(trust_score)))

    composite = (
        float(w["urgency"]) * u
        + float(w["value"]) * v
        + float(w["lead_score"]) * s
        + float(w["trust"]) * t
    )
    return round(composite, 2)


def build_why_not(
    winning_rule_id: str,
    trace_rows: list[dict[str, Any]],
    rules: dict[str, Any],
) -> str:
    """Build a concise explanation of the closest higher-precedence rule missed."""
    facts_by_rule = {r["rule_id"]: json.loads(r["facts_json"]) for r in trace_rows}

    if winning_rule_id == "RULE_01_SERVICE_ESCALATION":
        return "Highest-precedence rule matched (no higher rule missed)."

    # Customer branch: explain why not Service or Renewal
    f_svc = facts_by_rule.get("RULE_01_SERVICE_ESCALATION", {})
    if f_svc.get("order_count", 0) >= 1:
        if winning_rule_id in {"RULE_03_ONBOARDING", "RULE_04_ACTIVE_CUSTOMER"}:
            f_ren = facts_by_rule.get("RULE_02_RENEWAL_WINDOW", {})
            dtr = f_ren.get("days_to_renewal")
            win = f_ren.get("renewal_window_days", rules["renewal_window_days"])
            return f"Not Service: 0 open High tickets; Not Renewal_Window: {dtr}d left vs {win}d window."
        return "Not Service: 0 open High-severity tickets."

    # Non-customer branch: explain closest missed qualification threshold
    sql_thresh = int(rules["sql_threshold"])
    mql_thresh = int(rules["mql_threshold"])
    f_sql = facts_by_rule.get("RULE_10_SQL_INSIDE", {})
    score = int(f_sql.get("score", 0))

    if winning_rule_id in {"RULE_12_MQL", "RULE_13_SUBSCRIBER"}:
        return f"Not SQL: score {score} vs threshold {sql_thresh}"
    if winning_rule_id == "RULE_11_DORMANT":
        f_dor = facts_by_rule.get("RULE_11_DORMANT", {})
        days = f_dor.get("days_since_last_activity")
        d_lim = f_dor.get("dormant_after_days", rules["dormant_after_days"])
        return f"Not SQL (score {score} vs {sql_thresh}); inactive {days}d (> {d_lim}d dormant limit)."
    if winning_rule_id in {"RULE_09_SQL_ENTERPRISE", "RULE_10_SQL_INSIDE"}:
        return "Not Opportunity: 0 open opportunities."
    if winning_rule_id in {"RULE_06_OPPORTUNITY_ENTERPRISE", "RULE_07_OPPORTUNITY_INSIDE"}:
        return "Not Customer: 0 closed orders."
    if winning_rule_id == "RULE_08_LOST_OR_DISQUALIFIED":
        return "Not Opportunity: 0 open opportunities; suppressed by Lost/Disqualified status."
    return f"Missed earlier thresholds (score {score} vs MQL {mql_thresh}/SQL {sql_thresh})."


def rank_queues(
    lifecycle_df: pd.DataFrame,
    clean_frames: dict[str, pd.DataFrame],
    trace_df: pd.DataFrame,
    rules: dict[str, Any],
    as_of: date,
) -> pd.DataFrame:
    """Compute priority_score, why_not, and deterministic 1..N queue_rank per team."""
    if lifecycle_df.empty:
        return lifecycle_df

    df = lifecycle_df.copy()

    # Pre-aggregate per-lead value and urgency helpers
    clv_by_lead: dict[str, float] = {}
    urgent_renewal_leads: set[str] = set()
    if not clean_frames["orders"].empty:
        ord_grp = clean_frames["orders"].groupby("lead_id").agg(
            clv=("amount_usd", "sum"),
            max_end=("contract_end_date", "max"),
        )
        urgent_days = int(rules["renewal_urgent_days"])
        for lid, row in ord_grp.iterrows():
            clv_by_lead[lid] = float(row["clv"])
            delta = (row["max_end"] - as_of).days
            if 0 <= delta <= urgent_days:
                urgent_renewal_leads.add(lid)

    opp_val_by_lead: dict[str, float] = {}
    open_stages = set(rules["open_opp_stages"])
    if not clean_frames["opportunities"].empty:
        open_opps = clean_frames["opportunities"][clean_frames["opportunities"]["stage"].isin(open_stages)]
        if not open_opps.empty:
            opp_val_by_lead = open_opps.groupby("lead_id")["amount_usd"].max().to_dict()

    escalated_leads: set[str] = set()
    if not clean_frames["tickets"].empty:
        esc = clean_frames["tickets"][clean_frames["tickets"]["status"] == "Escalated"]
        escalated_leads = set(esc["lead_id"].tolist())

    csize_by_lead = {
        rec["lead_id"]: _safe_int(rec["company_size"])
        for rec in clean_frames["leads"][["lead_id", "company_size"]].to_dict(orient="records")
    }

    traces_by_lead: dict[str, list[dict[str, Any]]] = {}
    if not trace_df.empty:
        for rec in trace_df.sort_values(["lead_id", "rule_order"]).to_dict(orient="records"):
            traces_by_lead.setdefault(rec["lead_id"], []).append(rec)

    priority_scores: list[float] = []
    values_usd: list[float] = []
    why_nots: list[str] = []
    next_steps: list[str] = []

    for rec in df.to_dict(orient="records"):
        lid = rec["lead_id"]
        if lid in clv_by_lead:
            val_usd = clv_by_lead[lid]
        elif lid in opp_val_by_lead:
            val_usd = float(opp_val_by_lead[lid])
        elif csize_by_lead.get(lid) is not None:
            val_usd = float(csize_by_lead[lid]) * 40.0
        else:
            val_usd = 0.0

        ps = compute_priority_score(
            priority=rec["priority"],
            lead_score=int(rec["score"]),
            trust_score=int(rec["trust_score"]),
            value_usd=val_usd,
            has_urgent_renewal=(lid in urgent_renewal_leads),
            has_escalated_ticket=(lid in escalated_leads),
            rules=rules,
        )
        lead_trace = traces_by_lead.get(lid, [])
        priority_scores.append(ps)
        values_usd.append(val_usd)
        why_nots.append(build_why_not(rec["rule_id"], lead_trace, rules))
        next_steps.append(build_next_step(rec["rule_id"], lead_trace, rules))

    df["priority_score"] = priority_scores
    df["_value_usd"] = values_usd
    df["why_not"] = why_nots
    df["next_step"] = next_steps
    df["_tier_rank"] = df["priority"].map(PRIORITY_TIER_ORDER)

    df = df.sort_values(
        ["team", "_tier_rank", "priority_score", "_value_usd", "lead_id"],
        ascending=[True, True, False, False, True],
        kind="mergesort",
    ).reset_index(drop=True)
    df["queue_rank"] = df.groupby("team").cumcount() + 1

    return df.drop(columns=["_value_usd", "_tier_rank"]).sort_values("lead_id").reset_index(drop=True)

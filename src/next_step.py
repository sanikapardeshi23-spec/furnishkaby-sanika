"""Derive actionable `next_step` guidance strictly from decision-trace facts (Step 2b)."""

from __future__ import annotations

import json
from typing import Any


def _plural_days(n: int) -> str:
    return "day" if abs(n) == 1 else "days"


def build_next_step(
    winning_rule_id: str,
    trace_rows: list[dict[str, Any]],
    rules: dict[str, Any],
) -> str:
    """Derive a deterministic next_step string solely from lead_decision_trace facts."""
    facts = {r["rule_id"]: json.loads(r["facts_json"]) for r in trace_rows}

    if winning_rule_id == "RULE_01_SERVICE_ESCALATION":
        f1 = facts.get("RULE_01_SERVICE_ESCALATION", {})
        f2 = facts.get("RULE_02_RENEWAL_WINDOW", {})
        tid = f1.get("top_ticket_id") or "ticket"
        dtr = f2.get("days_to_renewal")
        win = int(f2.get("renewal_window_days", rules["renewal_window_days"]))
        if dtr is not None and 0 <= int(dtr) <= win:
            return f"Resolve ticket {tid} to unblock renewal ({int(dtr)}d left)"
        if dtr is not None and int(dtr) < 0:
            return f"Resolve ticket {tid} before Win-back outreach"
        return f"Resolve ticket {tid} to return to healthy status"

    if winning_rule_id == "RULE_02_RENEWAL_WINDOW":
        f2 = facts.get("RULE_02_RENEWAL_WINDOW", {})
        oid = f2.get("latest_order_id") or "contract"
        dtr = int(f2.get("days_to_renewal", 0))
        if dtr == 0:
            return f"Contract {oid} expires today; close renewal"
        return f"Close renewal for {oid} within {dtr} {_plural_days(dtr)}"

    if winning_rule_id == "RULE_03_ONBOARDING":
        f3 = facts.get("RULE_03_ONBOARDING", {})
        days_since = int(f3.get("days_since_latest_order", 0))
        onboard_days = int(f3.get("onboarding_days", rules["onboarding_days"]))
        days_left = max(1, (onboard_days - days_since) + 1)
        return f"Moves to Account Management in {days_left} {_plural_days(days_left)}"

    if winning_rule_id == "RULE_04_ACTIVE_CUSTOMER":
        f2 = facts.get("RULE_02_RENEWAL_WINDOW", {})
        dtr = int(f2.get("days_to_renewal", 0))
        win = int(f2.get("renewal_window_days", rules["renewal_window_days"]))
        days_until = max(1, dtr - win)
        return f"Renewal window opens in {days_until} {_plural_days(days_until)}"

    if winning_rule_id == "RULE_05_CHURNED_WINBACK":
        f5 = facts.get("RULE_05_CHURNED_WINBACK", {})
        exp = int(f5.get("days_expired", 0))
        return f"Win back lapsed account ({exp}d since expiry)"

    if winning_rule_id in {"RULE_06_OPPORTUNITY_ENTERPRISE", "RULE_07_OPPORTUNITY_INSIDE"}:
        f_opp = facts.get(winning_rule_id, {})
        oid = f_opp.get("top_opp_id") or "opportunity"
        st = f_opp.get("top_opp_stage") or "Open"
        return f"Advance {oid} ({st}) to Closed Won"

    if winning_rule_id == "RULE_08_LOST_OR_DISQUALIFIED":
        f8 = facts.get("RULE_08_LOST_OR_DISQUALIFIED", {})
        if f8.get("lead_status") == "Disqualified":
            return "No automated next step (Disqualified)"
        return "No automated next step (Lost / Closed Lost)"

    if winning_rule_id in {"RULE_09_SQL_ENTERPRISE", "RULE_10_SQL_INSIDE"}:
        return "Convert SQL to open Opportunity"

    if winning_rule_id == "RULE_11_DORMANT":
        f_sql = facts.get("RULE_10_SQL_INSIDE", {})
        score = int(f_sql.get("score", 0))
        sql_thresh = int(f_sql.get("sql_threshold", rules["sql_threshold"]))
        gap = max(1, sql_thresh - score)
        return f"Re-engage dormant lead (needs +{gap} score to reach SQL)"

    if winning_rule_id == "RULE_12_MQL":
        f_sql = facts.get("RULE_10_SQL_INSIDE", {})
        score = int(f_sql.get("score", 0))
        sql_thresh = int(f_sql.get("sql_threshold", rules["sql_threshold"]))
        gap = max(1, sql_thresh - score)
        return f"Needs +{gap} score to reach SQL"

    if winning_rule_id == "RULE_13_SUBSCRIBER":
        f_mql = facts.get("RULE_12_MQL", {})
        score = int(f_mql.get("score", 0))
        mql_thresh = int(f_mql.get("mql_threshold", rules["mql_threshold"]))
        gap = max(1, mql_thresh - score)
        return f"Needs +{gap} score to reach MQL"

    return "Manual RevOps audit required (no automated next step)"

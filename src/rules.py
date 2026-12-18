"""Lifecycle classification and deterministic routing engine (Step 6).

Evaluates all ordered precedence rules from config/rules.yaml against a lead's
fact bundle, logs every rule evaluation into lead_decision_trace, picks the
first matching rule for stage/team/priority/reason, and records remaining
signals in secondary_flags.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

import pandas as pd

from src.logging_utils import RunTracker

PRIORITY_RANK = {"P1": 1, "P2": 2, "P3": 3, "P4": 4}


@dataclass(frozen=True)
class FactBundle:
    """All pre-aggregated facts for one clean deduplicated lead."""

    lead: dict[str, Any]
    score: int
    activity_count: int
    last_activity_date: date | None
    days_since_last_activity: int | None
    opportunities: list[dict[str, Any]]
    orders: list[dict[str, Any]]
    tickets: list[dict[str, Any]]
    as_of: date
    rules: dict[str, Any]

    # Derived customer/pipeline summaries
    order_count: int
    clv_usd: float
    latest_order: dict[str, Any] | None
    latest_contract_end_order: dict[str, Any] | None
    days_to_renewal: int | None
    days_since_latest_order: int | None
    has_expired_prior_order: bool
    open_high_tickets: list[dict[str, Any]]
    open_non_high_tickets: list[dict[str, Any]]
    open_opps: list[dict[str, Any]]
    max_open_opp_amount: float
    has_closed_lost_opp: bool


def _clean_int(val: Any) -> int | None:
    """Convert Int64/float/NaN to Python int or None."""
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    if bool(pd.isna(val)):
        return None
    return int(val)


def build_fact_bundle(
    lead: dict[str, Any],
    score_rec: dict[str, Any],
    opportunities: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    tickets: list[dict[str, Any]],
    as_of: date,
    rules: dict[str, Any],
) -> FactBundle:
    """Aggregate child table facts for a single deduplicated lead."""
    lead_clean = dict(lead)
    lead_clean["company_size"] = _clean_int(lead_clean.get("company_size"))

    last_act_dt: date | None = score_rec.get("last_activity_date")
    if last_act_dt is not None and pd.isna(last_act_dt):
        last_act_dt = None
    days_since_act = (as_of - last_act_dt).days if last_act_dt is not None else None

    order_count = len(orders)
    clv_usd = round(sum(float(o["amount_usd"]) for o in orders), 2)
    latest_order = max(orders, key=lambda o: (o["order_date"], o["order_id"])) if orders else None
    latest_end_order = max(orders, key=lambda o: (o["contract_end_date"], o["order_id"])) if orders else None
    days_to_renewal = (latest_end_order["contract_end_date"] - as_of).days if latest_end_order else None
    days_since_order = (as_of - latest_order["order_date"]).days if latest_order else None
    has_expired_prior = any(o["contract_end_date"] < as_of for o in orders)

    open_statuses = set(rules["open_status_values"])
    high_sevs = set(rules["high_severity_values"])
    open_high = sorted(
        [t for t in tickets if t["status"] in open_statuses and t["severity"] in high_sevs],
        key=lambda t: (-t["opened_date"].toordinal(), t["ticket_id"]),
    )
    open_non_high = sorted(
        [t for t in tickets if t["status"] in open_statuses and t["severity"] not in high_sevs],
        key=lambda t: (-t["opened_date"].toordinal(), t["ticket_id"]),
    )

    open_stages = set(rules["open_opp_stages"])
    open_opps = sorted(
        [p for p in opportunities if p["stage"] in open_stages],
        key=lambda p: (-float(p["amount_usd"]), p["opp_id"]),
    )
    max_open_opp_amt = max((float(p["amount_usd"]) for p in open_opps), default=0.0)
    has_closed_lost = any(p["stage"] == rules["closed_lost_stage"] for p in opportunities)

    return FactBundle(
        lead=lead_clean,
        score=int(score_rec["score"]),
        activity_count=int(score_rec["activity_count"]),
        last_activity_date=last_act_dt,
        days_since_last_activity=days_since_act,
        opportunities=opportunities,
        orders=orders,
        tickets=tickets,
        as_of=as_of,
        rules=rules,
        order_count=order_count,
        clv_usd=clv_usd,
        latest_order=latest_order,
        latest_contract_end_order=latest_end_order,
        days_to_renewal=days_to_renewal,
        days_since_latest_order=days_since_order,
        has_expired_prior_order=has_expired_prior,
        open_high_tickets=open_high,
        open_non_high_tickets=open_non_high,
        open_opps=open_opps,
        max_open_opp_amount=max_open_opp_amt,
        has_closed_lost_opp=has_closed_lost,
    )


# --- Individual Rule Predicates (matching config/rules.yaml precedence_rules) ---

def _rule_01_service_escalation(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    matched = b.order_count >= 1 and len(b.open_high_tickets) >= 1
    top = b.open_high_tickets[0] if b.open_high_tickets else None
    facts = {
        "order_count": b.order_count,
        "open_high_ticket_count": len(b.open_high_tickets),
        "top_ticket_id": top["ticket_id"] if top else None,
        "top_ticket_status": top["status"] if top else None,
        "top_ticket_age_days": (b.as_of - top["opened_date"]).days if top else None,
        "days_to_renewal": b.days_to_renewal,
    }
    return matched, facts


def _rule_02_renewal_window(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    win = int(b.rules["renewal_window_days"])
    matched = (
        b.order_count >= 1
        and b.days_to_renewal is not None
        and 0 <= b.days_to_renewal <= win
    )
    facts = {
        "order_count": b.order_count,
        "latest_order_id": b.latest_contract_end_order["order_id"] if b.latest_contract_end_order else None,
        "contract_end_date": b.latest_contract_end_order["contract_end_date"].isoformat() if b.latest_contract_end_order else None,
        "days_to_renewal": b.days_to_renewal,
        "renewal_window_days": win,
        "clv_usd": b.clv_usd,
    }
    return matched, facts


def _rule_03_onboarding(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    onboard_days = int(b.rules["onboarding_days"])
    win = int(b.rules["renewal_window_days"])
    matched = (
        b.order_count >= 1
        and b.days_to_renewal is not None
        and b.days_to_renewal > win
        and b.days_since_latest_order is not None
        and b.days_since_latest_order <= onboard_days
    )
    facts = {
        "order_count": b.order_count,
        "latest_order_id": b.latest_order["order_id"] if b.latest_order else None,
        "days_since_latest_order": b.days_since_latest_order,
        "onboarding_days": onboard_days,
        "days_to_renewal": b.days_to_renewal,
    }
    return matched, facts


def _rule_04_active_customer(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    onboard_days = int(b.rules["onboarding_days"])
    win = int(b.rules["renewal_window_days"])
    matched = (
        b.order_count >= 1
        and b.days_to_renewal is not None
        and b.days_to_renewal > win
        and b.days_since_latest_order is not None
        and b.days_since_latest_order > onboard_days
    )
    facts = {
        "order_count": b.order_count,
        "days_since_latest_order": b.days_since_latest_order,
        "days_to_renewal": b.days_to_renewal,
        "clv_usd": b.clv_usd,
    }
    return matched, facts


def _rule_05_churned_winback(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    matched = b.order_count >= 1 and b.days_to_renewal is not None and b.days_to_renewal < 0
    facts = {
        "order_count": b.order_count,
        "latest_order_id": b.latest_contract_end_order["order_id"] if b.latest_contract_end_order else None,
        "contract_end_date": b.latest_contract_end_order["contract_end_date"].isoformat() if b.latest_contract_end_order else None,
        "days_expired": abs(b.days_to_renewal) if b.days_to_renewal is not None and b.days_to_renewal < 0 else None,
        "clv_usd": b.clv_usd,
    }
    return matched, facts


def _is_enterprise_opp(b: FactBundle) -> bool:
    emp_cut = int(b.rules["enterprise_cutoff"])
    deal_cut = float(b.rules["enterprise_deal_cutoff"])
    csize = b.lead["company_size"]
    return (csize is not None and csize >= emp_cut) or (b.max_open_opp_amount >= deal_cut)


def _rule_06_opportunity_enterprise(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    matched = b.order_count == 0 and len(b.open_opps) >= 1 and _is_enterprise_opp(b)
    top_opp = b.open_opps[0] if b.open_opps else None
    facts = {
        "order_count": b.order_count,
        "open_opp_count": len(b.open_opps),
        "top_opp_id": top_opp["opp_id"] if top_opp else None,
        "top_opp_stage": top_opp["stage"] if top_opp else None,
        "max_open_opp_amount": b.max_open_opp_amount,
        "company_size": b.lead["company_size"],
        "enterprise_cutoff": int(b.rules["enterprise_cutoff"]),
        "enterprise_deal_cutoff": float(b.rules["enterprise_deal_cutoff"]),
    }
    return matched, facts


def _rule_07_opportunity_inside(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    matched = b.order_count == 0 and len(b.open_opps) >= 1 and not _is_enterprise_opp(b)
    top_opp = b.open_opps[0] if b.open_opps else None
    facts = {
        "order_count": b.order_count,
        "open_opp_count": len(b.open_opps),
        "top_opp_id": top_opp["opp_id"] if top_opp else None,
        "top_opp_stage": top_opp["stage"] if top_opp else None,
        "max_open_opp_amount": b.max_open_opp_amount,
        "company_size": b.lead["company_size"],
    }
    return matched, facts


def _rule_08_lost_or_disqualified(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    status_lost = b.lead["lead_status"] in {"Lost", "Disqualified"}
    matched = b.order_count == 0 and len(b.open_opps) == 0 and (status_lost or b.has_closed_lost_opp)
    facts = {
        "lead_status": b.lead["lead_status"],
        "has_closed_lost_opp": b.has_closed_lost_opp,
        "score": b.score,
    }
    return matched, facts


def _qualifies_sql(b: FactBundle) -> bool:
    sql_thresh = int(b.rules["sql_threshold"])
    return b.score >= sql_thresh or b.lead["lead_status"] == "Qualified"


def _rule_09_sql_enterprise(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    emp_cut = int(b.rules["enterprise_cutoff"])
    csize = b.lead["company_size"]
    matched = (
        b.order_count == 0
        and len(b.open_opps) == 0
        and not (b.lead["lead_status"] in {"Lost", "Disqualified"} or b.has_closed_lost_opp)
        and _qualifies_sql(b)
        and csize is not None
        and csize >= emp_cut
    )
    facts = {
        "score": b.score,
        "sql_threshold": int(b.rules["sql_threshold"]),
        "lead_status": b.lead["lead_status"],
        "company_size": csize,
        "enterprise_cutoff": emp_cut,
    }
    return matched, facts


def _rule_10_sql_inside(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    emp_cut = int(b.rules["enterprise_cutoff"])
    csize = b.lead["company_size"]
    matched = (
        b.order_count == 0
        and len(b.open_opps) == 0
        and not (b.lead["lead_status"] in {"Lost", "Disqualified"} or b.has_closed_lost_opp)
        and _qualifies_sql(b)
        and (csize is None or csize < emp_cut)
    )
    facts = {
        "score": b.score,
        "sql_threshold": int(b.rules["sql_threshold"]),
        "lead_status": b.lead["lead_status"],
        "company_size": csize,
    }
    return matched, facts


def _rule_11_dormant(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    dormant_days = int(b.rules["dormant_after_days"])
    matched = (
        b.order_count == 0
        and len(b.open_opps) == 0
        and not (b.lead["lead_status"] in {"Lost", "Disqualified"} or b.has_closed_lost_opp)
        and not _qualifies_sql(b)
        and b.activity_count >= 1
        and b.days_since_last_activity is not None
        and b.days_since_last_activity > dormant_days
    )
    facts = {
        "activity_count": b.activity_count,
        "days_since_last_activity": b.days_since_last_activity,
        "dormant_after_days": dormant_days,
        "score": b.score,
    }
    return matched, facts


def _rule_12_mql(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    mql_thresh = int(b.rules["mql_threshold"])
    dormant_days = int(b.rules["dormant_after_days"])
    not_dormant = b.days_since_last_activity is None or b.days_since_last_activity <= dormant_days
    matched = (
        b.order_count == 0
        and len(b.open_opps) == 0
        and not (b.lead["lead_status"] in {"Lost", "Disqualified"} or b.has_closed_lost_opp)
        and not _qualifies_sql(b)
        and not_dormant
        and b.score >= mql_thresh
    )
    facts = {
        "score": b.score,
        "mql_threshold": mql_thresh,
        "days_since_last_activity": b.days_since_last_activity,
    }
    return matched, facts


def _rule_13_subscriber(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    mql_thresh = int(b.rules["mql_threshold"])
    dormant_days = int(b.rules["dormant_after_days"])
    not_dormant = b.days_since_last_activity is None or b.days_since_last_activity <= dormant_days
    matched = (
        b.order_count == 0
        and len(b.open_opps) == 0
        and b.lead["lead_status"] in {"New", "Working"}
        and not _qualifies_sql(b)
        and not_dormant
        and b.score < mql_thresh
    )
    facts = {
        "lead_status": b.lead["lead_status"],
        "score": b.score,
        "mql_threshold": mql_thresh,
        "activity_count": b.activity_count,
        "days_since_last_activity": b.days_since_last_activity,
    }
    return matched, facts


def _rule_14_needs_review(b: FactBundle) -> tuple[bool, dict[str, Any]]:
    # Catch-all safety net: always matches if reached (and evaluated in trace)
    matched = True
    facts = {
        "lead_status": b.lead["lead_status"],
        "order_count": b.order_count,
        "open_opp_count": len(b.open_opps),
        "score": b.score,
    }
    return matched, facts


RULE_FUNCTIONS: dict[str, Callable[[FactBundle], tuple[bool, dict[str, Any]]]] = {
    "RULE_01_SERVICE_ESCALATION": _rule_01_service_escalation,
    "RULE_02_RENEWAL_WINDOW": _rule_02_renewal_window,
    "RULE_03_ONBOARDING": _rule_03_onboarding,
    "RULE_04_ACTIVE_CUSTOMER": _rule_04_active_customer,
    "RULE_05_CHURNED_WINBACK": _rule_05_churned_winback,
    "RULE_06_OPPORTUNITY_ENTERPRISE": _rule_06_opportunity_enterprise,
    "RULE_07_OPPORTUNITY_INSIDE": _rule_07_opportunity_inside,
    "RULE_08_LOST_OR_DISQUALIFIED": _rule_08_lost_or_disqualified,
    "RULE_09_SQL_ENTERPRISE": _rule_09_sql_enterprise,
    "RULE_10_SQL_INSIDE": _rule_10_sql_inside,
    "RULE_11_DORMANT": _rule_11_dormant,
    "RULE_12_MQL": _rule_12_mql,
    "RULE_13_SUBSCRIBER": _rule_13_subscriber,
    "RULE_14_NEEDS_REVIEW": _rule_14_needs_review,
}


def _build_reason(
    rule_id: str,
    stage: str,
    team: str,
    b: FactBundle,
    facts: dict[str, Any],
) -> str:
    """Format human-readable reason naming real IDs, amounts, and dates."""
    if rule_id == "RULE_01_SERVICE_ESCALATION":
        t = b.open_high_tickets[0]
        age = (b.as_of - t["opened_date"]).days
        win = int(b.rules["renewal_window_days"])
        if b.days_to_renewal is not None and 0 <= b.days_to_renewal <= win:
            suppressed = f"renewal due in {b.days_to_renewal} days"
        elif b.days_to_renewal is not None and b.days_to_renewal < 0:
            suppressed = f"lapsed contract ({abs(b.days_to_renewal)}d expired)"
        else:
            suppressed = "standard customer outreach"
        return f"Open High-severity ticket {t['ticket_id']} ({t['status']}, {age} days old) outranks {suppressed}."

    if rule_id == "RULE_02_RENEWAL_WINDOW":
        o = b.latest_contract_end_order
        return (
            f"Latest contract {o['order_id']} ends on {o['contract_end_date'].isoformat()} "
            f"({b.days_to_renewal} days from {b.as_of.isoformat()}); CLV ${b.clv_usd:,.0f}."
        )

    if rule_id == "RULE_03_ONBOARDING":
        o = b.latest_order
        return (
            f"Recent order {o['order_id']} on {o['order_date'].isoformat()} "
            f"({b.days_since_latest_order} days ago, <= {b.rules['onboarding_days']}d window); CLV ${b.clv_usd:,.0f}."
        )

    if rule_id == "RULE_04_ACTIVE_CUSTOMER":
        o = b.latest_contract_end_order
        return (
            f"Active contract {o['order_id']} ends {o['contract_end_date'].isoformat()} "
            f"({b.days_to_renewal} days left); CLV ${b.clv_usd:,.0f}."
        )

    if rule_id == "RULE_05_CHURNED_WINBACK":
        o = b.latest_contract_end_order
        return (
            f"Contract {o['order_id']} expired on {o['contract_end_date'].isoformat()} "
            f"({abs(b.days_to_renewal)} days ago); prior CLV ${b.clv_usd:,.0f}."
        )

    if rule_id in {"RULE_06_OPPORTUNITY_ENTERPRISE", "RULE_07_OPPORTUNITY_INSIDE"}:
        opp = b.open_opps[0]
        return (
            f"Opportunity {opp['opp_id']} in {opp['stage']} (${opp['amount_usd']:,.0f}, "
            f"company_size={b.lead['company_size']}); routed to {team}."
        )

    if rule_id == "RULE_08_LOST_OR_DISQUALIFIED":
        return (
            f"Lost: lead_status={b.lead['lead_status']}, "
            f"closed_lost_opp={b.has_closed_lost_opp}, score={b.score}/100."
        )

    if rule_id in {"RULE_09_SQL_ENTERPRISE", "RULE_10_SQL_INSIDE"}:
        trigger = (
            f"score {b.score} >= {b.rules['sql_threshold']}"
            if b.score >= int(b.rules["sql_threshold"])
            else "lead_status=Qualified"
        )
        return f"SQL via {trigger} (company_size={b.lead['company_size']}); routed to {team}."

    if rule_id == "RULE_11_DORMANT":
        return (
            f"Dormant: last activity {b.days_since_last_activity}d ago "
            f"(> {b.rules['dormant_after_days']}d), score {b.score}/100."
        )

    if rule_id == "RULE_12_MQL":
        return f"MQL: score {b.score}/100 (>= {b.rules['mql_threshold']}), last activity {b.days_since_last_activity}d ago."

    if rule_id == "RULE_13_SUBSCRIBER":
        last_txt = f"{b.days_since_last_activity}d ago" if b.days_since_last_activity is not None else "none"
        return f"Subscriber: lead_status={b.lead['lead_status']}, score {b.score}/100, last activity {last_txt}."

    return f"Needs_Review: unexpected combination (status={b.lead['lead_status']}, score={b.score}, orders={b.order_count})."


def _build_secondary_flags(winning_rule_id: str, b: FactBundle) -> list[str]:
    """Collect secondary signals that also apply without overriding the winning stage."""
    flags: list[str] = []
    win = int(b.rules["renewal_window_days"])
    urgent = int(b.rules["renewal_urgent_days"])

    if b.order_count >= 1 and b.days_to_renewal is not None and 0 <= b.days_to_renewal <= win:
        if b.days_to_renewal <= urgent:
            flags.append("RENEWAL_URGENT_30D" if winning_rule_id == "RULE_02_RENEWAL_WINDOW" else "RENEWAL_WINDOW_30D")
        elif winning_rule_id != "RULE_02_RENEWAL_WINDOW":
            flags.append("RENEWAL_WINDOW_90D")

    if b.order_count >= 1 and len(b.open_opps) >= 1:
        flags.append("OPEN_OPPORTUNITY")

    if b.order_count >= 1 and len(b.open_non_high_tickets) >= 1:
        flags.append("OPEN_NON_HIGH_TICKET")

    if b.order_count >= 1 and b.days_to_renewal is not None and b.days_to_renewal >= 0 and b.has_expired_prior_order:
        flags.append("HAS_EXPIRED_PRIOR_ORDER")

    if winning_rule_id in {"RULE_06_OPPORTUNITY_ENTERPRISE", "RULE_07_OPPORTUNITY_INSIDE"} and b.lead["lead_status"] in {"Lost", "Disqualified"}:
        flags.append("PRIOR_LOST_STATUS")

    if winning_rule_id == "RULE_08_LOST_OR_DISQUALIFIED":
        if b.lead["lead_status"] == "Disqualified":
            flags.append("DISQUALIFIED_STATUS")
        if b.has_closed_lost_opp:
            flags.append("CLOSED_LOST_OPP")
        if b.score >= int(b.rules["sql_threshold"]):
            flags.append("HIGH_HISTORICAL_SCORE")

    if winning_rule_id == "RULE_11_DORMANT" and b.score >= int(b.rules["mql_threshold"]):
        flags.append("STALE_MQL_SCORE")

    return flags


def classify_lead(
    bundle: FactBundle,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Evaluate all rules in precedence order for one lead; return lifecycle + trace rows."""
    rules_list = bundle.rules["precedence_rules"]
    trace_rows: list[dict[str, Any]] = []
    winner: dict[str, Any] | None = None
    winner_facts: dict[str, Any] = {}

    for order_idx, rule_cfg in enumerate(rules_list, start=1):
        rid = rule_cfg["rule_id"]
        fn = RULE_FUNCTIONS[rid]
        matched, facts = fn(bundle)

        trace_rows.append(
            {
                "lead_id": bundle.lead["lead_id"],
                "as_of_date": bundle.as_of,
                "rules_version": bundle.rules["rules_version"],
                "rule_id": rid,
                "rule_order": order_idx,
                "evaluated": True,
                "matched": bool(matched),
                "facts_json": json.dumps(facts, sort_keys=True),
            }
        )
        if matched and winner is None:
            winner = rule_cfg
            winner_facts = facts

    assert winner is not None, f"No rule matched for lead {bundle.lead['lead_id']}"

    win_id = winner["rule_id"]
    priority = winner["default_priority"]
    if win_id == "RULE_02_RENEWAL_WINDOW" and bundle.days_to_renewal is not None:
        if bundle.days_to_renewal <= int(bundle.rules["renewal_urgent_days"]):
            priority = "P1"

    reason = _build_reason(win_id, winner["stage"], winner["team"], bundle, winner_facts)
    secondary = _build_secondary_flags(win_id, bundle)

    lifecycle_row = {
        "lead_id": bundle.lead["lead_id"],
        "stage": winner["stage"],
        "team": winner["team"],
        "priority": priority,
        "score": bundle.score,
        "priority_score": 0.0,  # Phase 4 queue ranking hook
        "queue_rank": 0,        # Assigned deterministically in load.py
        "trust_score": int(bundle.lead.get("trust_score", 100)),
        "rule_id": win_id,
        "reason": reason,
        "why_not": None,        # Phase 4 differentiator hook
        "next_step": "",        # Derived from decision trace in ranking/next_step
        "secondary_flags": json.dumps(secondary),
        "rules_version": bundle.rules["rules_version"],
        "as_of_date": bundle.as_of,
    }
    return lifecycle_row, trace_rows


def classify_all(
    clean_frames: dict[str, pd.DataFrame],
    scores_df: pd.DataFrame,
    rules: dict[str, Any],
    as_of: date,
    tracker: RunTracker | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Classify every clean lead and return (lead_lifecycle_df, lead_decision_trace_df)."""
    lc_cols = [
        "lead_id", "stage", "team", "priority", "score", "priority_score",
        "queue_rank", "trust_score", "rule_id", "reason", "why_not",
        "next_step", "secondary_flags", "rules_version", "as_of_date",
    ]
    tr_cols = [
        "lead_id", "as_of_date", "rules_version", "rule_id",
        "rule_order", "evaluated", "matched", "facts_json",
    ]

    leads_df = clean_frames["leads"]
    if leads_df.empty:
        if tracker:
            tracker.log_stage("classify_leads", 0, 0, 0)
        return pd.DataFrame(columns=lc_cols), pd.DataFrame(columns=tr_cols)

    scores_by_lead = {r["lead_id"]: r for r in scores_df.to_dict(orient="records")}
    opps_by_lead: dict[str, list[dict[str, Any]]] = {}
    for r in clean_frames["opportunities"].to_dict(orient="records"):
        opps_by_lead.setdefault(r["lead_id"], []).append(r)

    orders_by_lead: dict[str, list[dict[str, Any]]] = {}
    for r in clean_frames["orders"].to_dict(orient="records"):
        orders_by_lead.setdefault(r["lead_id"], []).append(r)

    tickets_by_lead: dict[str, list[dict[str, Any]]] = {}
    for r in clean_frames["tickets"].to_dict(orient="records"):
        tickets_by_lead.setdefault(r["lead_id"], []).append(r)

    lifecycle_rows: list[dict[str, Any]] = []
    trace_rows: list[dict[str, Any]] = []

    for lead_rec in leads_df.sort_values("lead_id").to_dict(orient="records"):
        lid = lead_rec["lead_id"]
        bundle = build_fact_bundle(
            lead=lead_rec,
            score_rec=scores_by_lead[lid],
            opportunities=opps_by_lead.get(lid, []),
            orders=orders_by_lead.get(lid, []),
            tickets=tickets_by_lead.get(lid, []),
            as_of=as_of,
            rules=rules,
        )
        lc_row, tr_rows = classify_lead(bundle)
        lifecycle_rows.append(lc_row)
        trace_rows.extend(tr_rows)

    lifecycle_df = pd.DataFrame(lifecycle_rows, columns=lc_cols)
    trace_df = pd.DataFrame(trace_rows, columns=tr_cols)

    # Assign deterministic per-team queue_rank (priority ASC, score DESC, lead_id ASC)
    lifecycle_df["_pr_rank"] = lifecycle_df["priority"].map(PRIORITY_RANK)
    lifecycle_df = lifecycle_df.sort_values(
        ["team", "_pr_rank", "score", "lead_id"],
        ascending=[True, True, False, True],
        kind="mergesort",
    ).reset_index(drop=True)
    lifecycle_df["queue_rank"] = lifecycle_df.groupby("team").cumcount() + 1
    lifecycle_df = lifecycle_df.drop(columns=["_pr_rank"]).sort_values("lead_id").reset_index(drop=True)

    # Assertions required by Step 6
    assert len(lifecycle_df) == len(leads_df), "Expected 1 lifecycle row per clean lead"
    assert lifecycle_df["stage"].isna().sum() == 0, "Null stage detected"
    assert lifecycle_df["team"].isna().sum() == 0, "Null team detected"
    assert len(trace_df) == len(leads_df) * len(rules["precedence_rules"]), "Incomplete decision trace"

    first_matched = (
        trace_df[trace_df["matched"]]
        .sort_values(["lead_id", "rule_order"])
        .groupby("lead_id")
        .first()
        .reset_index()
    )
    rule_to_stage = {r["rule_id"]: r["stage"] for r in rules["precedence_rules"]}
    merged_check = lifecycle_df[["lead_id", "rule_id", "stage"]].merge(
        first_matched[["lead_id", "rule_id"]], on="lead_id", suffixes=("_lc", "_tr")
    )
    assert (merged_check["rule_id_lc"] == merged_check["rule_id_tr"]).all(), "Trace winning rule mismatch"
    assert (merged_check["rule_id_tr"].map(rule_to_stage) == merged_check["stage"]).all(), "Trace stage mismatch"

    if tracker:
        tracker.log_stage("classify_leads", len(leads_df), len(lifecycle_df), 0)

    return lifecycle_df, trace_df

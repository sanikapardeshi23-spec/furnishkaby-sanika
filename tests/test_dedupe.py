"""Unit tests for Step 4 deduplication and child re-pointing (src/dedupe.py)."""

import json
from datetime import date
from pathlib import Path

import pandas as pd

from src.clean import clean_all
from src.config import load_rules
from src.dedupe import dedupe_and_repoint_all, dedupe_leads
from src.extract import extract_all

AS_OF = date(2026, 11, 16)


def _lead_row(
    lead_id: str,
    email: str,
    phone: str | None = None,
    company: str | None = "Acme",
    company_size: int | None = 100,
    industry: str | None = "Software",
    country: str | None = "India",
    lead_status: str = "New",
    created_date: date = date(2026, 10, 1),
    owner: str = "a.rao",
) -> dict:
    return {
        "lead_id": lead_id,
        "first_name": "Ada",
        "last_name": "Lovelace",
        "email": email,
        "phone": phone,
        "company": company,
        "company_size": company_size,
        "industry": industry,
        "country": country,
        "source": "Website",
        "lead_status": lead_status,
        "created_date": created_date,
        "owner": owner,
        "dq_flags": "[]",
        "source_file": "leads.csv",
        "source_row_id": "2",
    }


def test_dedupe_survivor_completeness_recency_and_tiebreak():
    # Completeness wins first (L2 has phone, L1 doesn't)
    df1 = pd.DataFrame([
        _lead_row("L1", "a@x.com", phone=None, created_date=date(2026, 11, 1)),
        _lead_row("L2", "a@x.com", phone="+919876543210", created_date=date(2026, 10, 1)),
    ])
    out1, map1 = dedupe_leads(df1, AS_OF)
    assert len(out1) == 1
    assert out1.loc[0, "lead_id"] == "L2"

    # Equal completeness -> most recent created_date wins; tie -> lowest lead_id
    df2 = pd.DataFrame([
        _lead_row("L9", "b@x.com", phone=None, created_date=date(2026, 11, 10)),
        _lead_row("L3", "b@x.com", phone=None, created_date=date(2026, 11, 10)),
        _lead_row("L1", "b@x.com", phone=None, created_date=date(2026, 11, 1)),
    ])
    out2, _ = dedupe_leads(df2, AS_OF)
    assert out2.loc[0, "lead_id"] == "L3"


def test_dedupe_conflict_flag_and_phone_match():
    df = pd.DataFrame([
        _lead_row("L1", "one@x.com", phone="+919999999999", lead_status="New", owner="a.rao"),
        _lead_row("L2", "two@x.com", phone="+919999999999", lead_status="Qualified", owner="m.chen"),
    ])
    out, id_map = dedupe_leads(df, AS_OF)
    assert len(out) == 1
    assert out.loc[0, "lead_status"] == "Qualified"
    assert "DUPLICATE_MERGED_CONFLICT" in json.loads(out.loc[0, "dq_flags"])
    assert id_map.loc[id_map["raw_lead_id"] == "L2", "match_key"].iloc[0] == "phone"


def test_dedupe_and_repoint_real_data():
    root = Path(__file__).resolve().parent.parent
    rules = load_rules(root / "config" / "rules.yaml")
    raw = extract_all(root / "data" / "raw")
    cleaned, _ = clean_all(raw, rules, AS_OF)
    final, id_map, child_rejects = dedupe_and_repoint_all(cleaned, AS_OF)

    assert len(final["leads"]) == 240
    assert len(id_map) == 250
    assert len(final["activities"]) == 942  # 959 - 6 exact dups - 6 missing-ID orphans - 5 quarantined-lead orphans
    assert len(final["opportunities"]) == 99
    assert len(final["orders"]) == 66        # 68 - 2 orphans (L7771, L7772)
    assert len(final["tickets"]) == 81       # 82 - 1 orphan (L7773)
    codes = child_rejects["reason_code"].value_counts().to_dict()
    assert codes == {
        "DUPLICATE_ACTIVITY": 6,
        "ORPHAN_ACTIVITY": 11,
        "ORPHAN_ORDER": 2,
        "ORPHAN_TICKET": 1,
    }


def test_event_before_lead_created_uses_cluster_first_seen_date():
    # L2 is newer (2026-11-15) and wins survivor on completeness (has phone),
    # while L1 has earliest cluster created_date (2026-01-10 -> first_seen_date).
    leads_df = pd.DataFrame([
        _lead_row("L1", "dup@x.com", phone=None, created_date=date(2026, 1, 10)),
        _lead_row("L2", "dup@x.com", phone="+919876543210", created_date=date(2026, 11, 15)),
    ])
    acts_df = pd.DataFrame([
        # Pre-cleaned against L2 (2026-11-15), so raw clean flagged it; should clear against first_seen 2026-01-10
        {"activity_id": "A1", "lead_id": "L2", "activity_type": "call", "activity_date": date(2026, 8, 1), "dq_flags": '["EVENT_BEFORE_LEAD_CREATED"]', "source_file": "activities.csv", "source_row_id": "2"},
        # Earlier than cluster first_seen_date 2026-01-10 -> must stay flagged
        {"activity_id": "A2", "lead_id": "L2", "activity_type": "call", "activity_date": date(2025, 12, 20), "dq_flags": '["EVENT_BEFORE_LEAD_CREATED"]', "source_file": "activities.csv", "source_row_id": "3"},
    ])
    empty_child = lambda cols: pd.DataFrame(columns=cols)
    cleaned = {
        "leads": leads_df,
        "activities": acts_df,
        "opportunities": empty_child(["opp_id", "lead_id", "stage", "amount_usd", "close_date", "dq_flags", "source_file", "source_row_id"]),
        "orders": empty_child(["order_id", "lead_id", "order_date", "amount_usd", "contract_end_date", "dq_flags", "source_file", "source_row_id"]),
        "tickets": empty_child(["ticket_id", "lead_id", "opened_date", "status", "severity", "dq_flags", "source_file", "source_row_id"]),
    }
    final, _, _ = dedupe_and_repoint_all(cleaned, AS_OF)
    assert final["leads"].loc[0, "first_seen_date"] == date(2026, 1, 10)
    a1_flags = json.loads(final["activities"].loc[final["activities"]["activity_id"] == "A1", "dq_flags"].iloc[0])
    a2_flags = json.loads(final["activities"].loc[final["activities"]["activity_id"] == "A2", "dq_flags"].iloc[0])
    assert "EVENT_BEFORE_LEAD_CREATED" not in a1_flags
    assert "EVENT_BEFORE_LEAD_CREATED" in a2_flags

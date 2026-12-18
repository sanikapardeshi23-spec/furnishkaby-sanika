"""Tests for Step 2c Cost of Dirty Data summary (src/dq_cost.py)."""

import json
from pathlib import Path

import pandas as pd

from src.dq_cost import compute_dq_impact, write_dq_impact


def test_dq_impact_calculates_orphan_revenue_and_counts(tmp_path: Path):
    rej = pd.DataFrame([
        {"source_file": "orders.csv", "source_row_id": "68", "reason_code": "ORPHAN_ORDER", "reason_text": "missing lead", "raw_record": json.dumps({"order_id": "O67", "amount_usd": 9000.0}), "as_of_date": "2026-11-16"},
        {"source_file": "orders.csv", "source_row_id": "69", "reason_code": "ORPHAN_ORDER", "reason_text": "missing lead", "raw_record": json.dumps({"order_id": "O68", "amount": "$9,000"}), "as_of_date": "2026-11-16"},
        {"source_file": "tickets.csv", "source_row_id": "83", "reason_code": "ORPHAN_TICKET", "reason_text": "missing lead", "raw_record": json.dumps({"ticket_id": "T82", "status": "Open", "severity": "High"}), "as_of_date": "2026-11-16"},
        {"source_file": "activities.csv", "source_row_id": "960", "reason_code": "DUPLICATE_ACTIVITY", "reason_text": "dup", "raw_record": json.dumps({"activity_id": "A1"}), "as_of_date": "2026-11-16"},
        {"source_file": "activities.csv", "source_row_id": "950", "reason_code": "ORPHAN_ACTIVITY", "reason_text": "orphan", "raw_record": json.dumps({"activity_id": "A2"}), "as_of_date": "2026-11-16"},
        {"source_file": "leads.csv", "source_row_id": "252", "reason_code": "MISSING_EMAIL_ANON", "reason_text": "blank", "raw_record": json.dumps({"lead_id": "L8000"}), "as_of_date": "2026-11-16"},
    ])
    out_csv = tmp_path / "dq_impact.csv"
    df = write_dq_impact(rej, out_csv)
    assert out_csv.exists()
    assert b"\r\n" not in out_csv.read_bytes()

    ord_row = df[df["reason_code"] == "ORPHAN_ORDER"].iloc[0]
    assert ord_row["orders_affected"] == 2
    assert ord_row["order_amount_usd"] == 18000.0
    assert df[df["reason_code"] == "ORPHAN_TICKET"].iloc[0]["high_sev_open_tickets"] == 1
    assert df[df["reason_code"] == "DUPLICATE_ACTIVITY"].iloc[0]["activities_lost"] == 0
    assert df[df["reason_code"] == "ORPHAN_ACTIVITY"].iloc[0]["activities_lost"] == 1
    assert df[df["reason_code"] == "MISSING_EMAIL_ANON"].iloc[0]["leads_affected"] == 1


def test_dq_impact_empty_rejects():
    empty = pd.DataFrame(columns=["source_file", "source_row_id", "reason_code", "reason_text", "raw_record", "as_of_date"])
    df = compute_dq_impact(empty)
    assert len(df) == 0

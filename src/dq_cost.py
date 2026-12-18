"""Quantify the business cost of quarantined records (Step 2c).

Reads rejects records (from DataFrame or output/rejects.csv), extracts dollar
amounts and entity counts from raw_record JSON, and writes output/dq_impact.csv
summarizing orphan order revenue at risk, lost leads, lost activities, and
unrouted high-severity tickets per reason_code.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

DQ_IMPACT_COLUMNS = [
    "reason_code",
    "source_file",
    "reject_count",
    "leads_affected",
    "activities_lost",
    "orders_affected",
    "order_amount_usd",
    "tickets_affected",
    "high_sev_open_tickets",
    "impact_summary",
]


def _parse_raw_usd(raw_obj: dict[str, Any]) -> float:
    """Extract numeric USD amount from either amount_usd or formatted amount string."""
    if "amount_usd" in raw_obj and raw_obj["amount_usd"] is not None:
        return round(float(raw_obj["amount_usd"]), 2)
    raw_amt = str(raw_obj.get("amount", "")).strip()
    if not raw_amt:
        return 0.0
    cleaned = re.sub(r"[$€£₹,\s]", "", raw_amt)
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return 0.0


def compute_dq_impact(rejects_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate business impact metrics by (reason_code, source_file)."""
    if rejects_df.empty:
        return pd.DataFrame(columns=DQ_IMPACT_COLUMNS)

    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for rec in rejects_df.to_dict(orient="records"):
        rc = str(rec["reason_code"])
        sf = str(rec["source_file"])
        raw_obj = json.loads(rec["raw_record"]) if rec.get("raw_record") else {}

        key = (rc, sf)
        bucket = grouped.setdefault(
            key,
            {
                "reason_code": rc,
                "source_file": sf,
                "reject_count": 0,
                "leads_affected": 0,
                "activities_lost": 0,
                "orders_affected": 0,
                "order_amount_usd": 0.0,
                "tickets_affected": 0,
                "high_sev_open_tickets": 0,
                "_ids": [],
            },
        )
        bucket["reject_count"] += 1

        if sf == "leads.csv":
            bucket["leads_affected"] += 1
            if raw_obj.get("lead_id"):
                bucket["_ids"].append(str(raw_obj["lead_id"]))
        elif sf == "activities.csv":
            if rc != "DUPLICATE_ACTIVITY":
                bucket["activities_lost"] += 1
            if raw_obj.get("activity_id"):
                bucket["_ids"].append(str(raw_obj["activity_id"]))
        elif sf == "orders.csv":
            bucket["orders_affected"] += 1
            bucket["order_amount_usd"] = round(bucket["order_amount_usd"] + _parse_raw_usd(raw_obj), 2)
            if raw_obj.get("order_id"):
                bucket["_ids"].append(str(raw_obj["order_id"]))
        elif sf == "tickets.csv":
            bucket["tickets_affected"] += 1
            if raw_obj.get("severity") == "High" and raw_obj.get("status") in {"Open", "Pending", "Escalated"}:
                bucket["high_sev_open_tickets"] += 1
            if raw_obj.get("ticket_id"):
                bucket["_ids"].append(str(raw_obj["ticket_id"]))

    rows: list[dict[str, Any]] = []
    for bucket in grouped.values():
        rc = bucket["reason_code"]
        cnt = bucket["reject_count"]
        ids_sample = ", ".join(sorted(bucket["_ids"])[:4])
        if bucket["orders_affected"] > 0:
            summary = f"${bucket['order_amount_usd']:,.0f} USD across {bucket['orders_affected']} unlinked orders ({ids_sample})"
        elif bucket["high_sev_open_tickets"] > 0:
            summary = f"{bucket['high_sev_open_tickets']} High-severity open ticket unrouted ({ids_sample})"
        elif bucket["leads_affected"] > 0:
            summary = f"{bucket['leads_affected']} unusable lead records quarantined ({ids_sample})"
        elif rc == "DUPLICATE_ACTIVITY":
            summary = f"{cnt} duplicate activity copies removed (0 unique signals lost)"
        elif bucket["activities_lost"] > 0:
            summary = f"{bucket['activities_lost']} activity touchpoints excluded from scoring"
        else:
            summary = f"{cnt} records quarantined"

        rows.append(
            {
                "reason_code": rc,
                "source_file": bucket["source_file"],
                "reject_count": cnt,
                "leads_affected": bucket["leads_affected"],
                "activities_lost": bucket["activities_lost"],
                "orders_affected": bucket["orders_affected"],
                "order_amount_usd": bucket["order_amount_usd"],
                "tickets_affected": bucket["tickets_affected"],
                "high_sev_open_tickets": bucket["high_sev_open_tickets"],
                "impact_summary": summary,
            }
        )

    out_df = pd.DataFrame(rows, columns=DQ_IMPACT_COLUMNS)
    return out_df.sort_values(
        ["order_amount_usd", "high_sev_open_tickets", "reject_count", "reason_code"],
        ascending=[False, False, False, True],
        kind="mergesort",
    ).reset_index(drop=True)


def write_dq_impact(rejects_df: pd.DataFrame, out_path: Path) -> pd.DataFrame:
    """Compute DQ impact table and write output/dq_impact.csv with LF line endings."""
    impact_df = compute_dq_impact(rejects_df)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    impact_df.to_csv(out_path, index=False, lineterminator="\n", encoding="utf-8")
    return impact_df


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Cost of Dirty Data impact summary from rejects.csv.")
    parser.add_argument("--rejects", default="output/rejects.csv", help="Path to rejects.csv.")
    parser.add_argument("--out", default="output/dq_impact.csv", help="Output dq_impact.csv path.")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    rej_path = Path(args.rejects) if Path(args.rejects).is_absolute() else root / args.rejects
    out_path = Path(args.out) if Path(args.out).is_absolute() else root / args.out

    rej_df = pd.read_csv(rej_path, dtype=str, keep_default_na=False)
    impact_df = write_dq_impact(rej_df, out_path)
    print(f"Wrote DQ impact ({len(impact_df)} reason rows) -> {out_path}")


if __name__ == "__main__":
    main()

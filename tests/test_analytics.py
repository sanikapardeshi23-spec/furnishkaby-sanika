"""Tests cross-checking Part C DuckDB SQL queries against independent pandas math."""

from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from src.pipeline import run_pipeline
from src.run_analytics import run_analytics

AS_OF = date(2026, 11, 16)

SQL_OR_BETTER = {
    "SQL",
    "Opportunity",
    "Customer_Onboarding",
    "Customer_Active",
    "Customer_Renewal_Window",
    "Customer_Service_Risk",
    "Customer_Lapsed",
}


def test_analytics_sql_matches_independent_pandas(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "analytics.duckdb"
    out_dir = tmp_path / "out"
    res = run_pipeline(
        as_of=AS_OF,
        db_path=db_path,
        out_dir=out_dir,
        rules_path=root / "config" / "rules.yaml",
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )

    md_out = tmp_path / "analytics_results.md"
    sql_results = run_analytics(db_path, root / "sql" / "analytics.sql", md_out)
    assert len(sql_results) == 5
    assert md_out.exists()

    lc = res["lifecycle_df"]
    clean_leads = res["final_frames"]["leads"]
    clean_orders = res["final_frames"]["orders"]
    clean_tickets = res["final_frames"]["tickets"]

    # Q1: leads per stage
    q1_sql = dict(zip(sql_results[0]["df"]["stage"], sql_results[0]["df"]["lead_count"]))
    q1_pd = lc["stage"].value_counts().to_dict()
    assert q1_sql == q1_pd

    # Q2: workload per team x priority
    q2_df = sql_results[1]["df"]
    q2_sql = {(r["team"], r["priority"]): int(r["lead_count"]) for _, r in q2_df.iterrows()}
    q2_pd = {(k[0], k[1]): int(v) for k, v in lc.groupby(["team", "priority"]).size().items()}
    assert q2_sql == q2_pd

    # Q3: CLV in 90-day renewal window
    ord_agg = clean_orders.groupby("lead_id").agg(
        clv_usd=("amount_usd", "sum"),
        latest_end=("contract_end_date", "max"),
    ).reset_index()
    win_end = AS_OF + timedelta(days=90)
    ren_pd = ord_agg[(ord_agg["latest_end"] >= AS_OF) & (ord_agg["latest_end"] <= win_end)]
    q3_df = sql_results[2]["df"]
    tot_row = q3_df[q3_df["routed_team"] == "TOTAL_RENEWAL_WINDOW"].iloc[0]
    assert int(tot_row["customer_count"]) == len(ren_pd)
    assert abs(float(tot_row["total_clv_usd"]) - float(ren_pd["clv_usd"].sum())) < 0.01

    # Q4: lead source share of SQL-or-better
    joined = clean_leads[["lead_id", "source"]].merge(lc[["lead_id", "stage"]], on="lead_id")
    joined["ok"] = joined["stage"].isin(SQL_OR_BETTER)
    pd_q4 = joined.groupby("source").agg(total=("lead_id", "count"), ok=("ok", "sum")).reset_index()
    pd_q4["pct"] = (100.0 * pd_q4["ok"] / pd_q4["total"]).round(2)
    q4_df = sql_results[3]["df"]
    for _, row in q4_df.iterrows():
        match = pd_q4[pd_q4["source"] == row["source"]].iloc[0]
        assert int(row["total_leads"]) == int(match["total"])
        assert int(row["sql_or_better_leads"]) == int(match["ok"])
        assert abs(float(row["sql_or_better_share_pct"]) - float(match["pct"])) < 0.01

    # Q5: customers with high-severity open ticket ranked by CLV
    open_high = clean_tickets[
        clean_tickets["status"].isin(["Open", "Pending", "Escalated"])
        & (clean_tickets["severity"] == "High")
    ]["lead_id"].unique()
    q5_pd = ord_agg[ord_agg["lead_id"].isin(open_high)].sort_values(["clv_usd", "lead_id"], ascending=[False, True])
    q5_df = sql_results[4]["df"]
    assert q5_df["lead_id"].tolist() == q5_pd["lead_id"].tolist()
    assert [round(float(x), 2) for x in q5_df["clv_usd"]] == [round(float(x), 2) for x in q5_pd["clv_usd"]]

"""Idempotent DuckDB warehouse loader and deterministic CSV writers (Step 7)."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.dq_cost import write_dq_impact
from src.logging_utils import RunTracker

PRIORITY_RANK = {"P1": 1, "P2": 2, "P3": 3, "P4": 4}

QUEUE_COLUMNS = [
    "queue_rank",
    "lead_id",
    "name",
    "company",
    "email",
    "phone",
    "stage",
    "priority",
    "priority_score",
    "score",
    "trust_score",
    "reason",
    "next_step",
    "secondary_flags",
    "rules_version",
    "as_of_date",
]

REJECT_TABLE_COLUMNS = [
    "source_file",
    "source_row_id",
    "reason_code",
    "reason_text",
    "raw_record",
    "as_of_date",
]


def slugify_team_name(team: str) -> str:
    """Convert a team display name into a deterministic snake_case file stem."""
    return re.sub(r"[^a-z0-9]+", "_", team.lower()).strip("_")


def _insert_df(con: duckdb.DuckDBPyConnection, table: str, df: pd.DataFrame) -> None:
    """Insert a DataFrame into a DuckDB table using explicit column names."""
    if df.empty:
        return
    cols_sql = ", ".join(f'"{c}"' for c in df.columns)
    con.register("_tmp_load", df)
    con.execute(f"INSERT INTO {table} ({cols_sql}) SELECT {cols_sql} FROM _tmp_load")
    con.unregister("_tmp_load")


def load_warehouse(
    con: duckdb.DuckDBPyConnection,
    *,
    clean_frames: dict[str, pd.DataFrame],
    lead_id_map: pd.DataFrame,
    scores_df: pd.DataFrame,
    lifecycle_df: pd.DataFrame,
    trace_df: pd.DataFrame,
    rejects_df: pd.DataFrame,
    tracker: RunTracker,
    as_of: date,
    rules_version: str,
) -> None:
    """Persist all pipeline outputs to DuckDB inside one atomic transaction."""
    con.execute("BEGIN TRANSACTION")
    try:
        # 1. Clean entity/child tables (keyed by as_of_date)
        lead_cols = [
            "lead_id", "first_name", "last_name", "email", "phone", "company",
            "company_size", "industry", "country", "source", "lead_status",
            "created_date", "first_seen_date", "owner", "dq_flags",
            "trust_score", "trust_breakdown",
        ]
        c_leads = clean_frames["leads"][lead_cols].copy()
        c_leads["as_of_date"] = as_of
        con.execute("DELETE FROM clean_leads WHERE as_of_date = ?", [as_of])
        _insert_df(con, "clean_leads", c_leads)

        child_specs = [
            ("clean_activities", "activities", ["activity_id", "lead_id", "raw_lead_id", "activity_type", "activity_date", "dq_flags"]),
            ("clean_opportunities", "opportunities", ["opp_id", "lead_id", "raw_lead_id", "stage", "amount_usd", "close_date", "dq_flags"]),
            ("clean_orders", "orders", ["order_id", "lead_id", "raw_lead_id", "order_date", "amount_usd", "contract_end_date", "dq_flags"]),
            ("clean_tickets", "tickets", ["ticket_id", "lead_id", "raw_lead_id", "opened_date", "status", "severity", "dq_flags"]),
        ]
        for db_table, key, cols in child_specs:
            con.execute(f"DELETE FROM {db_table} WHERE as_of_date = ?", [as_of])
            c_df = clean_frames[key][cols].copy()
            c_df["as_of_date"] = as_of
            _insert_df(con, db_table, c_df)

        # 2. Lead ID map
        con.execute("DELETE FROM lead_id_map WHERE as_of_date = ?", [as_of])
        _insert_df(con, "lead_id_map", lead_id_map)

        # 3. Versioned scoring, lifecycle & decision trace
        for tbl in ("lead_score", "lead_lifecycle", "lead_decision_trace", "lead_lifecycle_snapshot"):
            con.execute(f"DELETE FROM {tbl} WHERE as_of_date = ? AND rules_version = ?", [as_of, rules_version])
        _insert_df(con, "lead_score", scores_df)
        _insert_df(con, "lead_lifecycle", lifecycle_df)
        _insert_df(con, "lead_decision_trace", trace_df)
        snap_df = lifecycle_df[["as_of_date", "lead_id", "stage", "team", "rules_version"]].copy()
        _insert_df(con, "lead_lifecycle_snapshot", snap_df)

        # 4. Rejects
        con.execute("DELETE FROM rejects WHERE as_of_date = ?", [as_of])
        rej_out = rejects_df[REJECT_TABLE_COLUMNS].copy() if not rejects_df.empty else pd.DataFrame(columns=REJECT_TABLE_COLUMNS)
        _insert_df(con, "rejects", rej_out)

        # 5. Run log (replace same deterministic run_id + as_of_date for idempotent re-runs)
        con.execute("DELETE FROM run_log WHERE run_id = ? AND as_of_date = ?", [tracker.run_id, as_of])
        tracker.log_stage("load_warehouse", len(lifecycle_df), len(lifecycle_df), len(rej_out))
        run_log_df = pd.DataFrame(tracker.to_records())
        _insert_df(con, "run_log", run_log_df)

        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def write_queues_and_rejects(
    out_dir: Path,
    clean_leads_df: pd.DataFrame,
    lifecycle_df: pd.DataFrame,
    rejects_df: pd.DataFrame,
    rules: dict[str, Any],
    as_of: date,
) -> dict[str, Path]:
    """Write one deterministic CSV queue per configured team + rejects.csv."""
    queues_dir = out_dir / "queues"
    queues_dir.mkdir(parents=True, exist_ok=True)

    # Remove stale queue CSVs from earlier runs
    for old_file in queues_dir.glob("*.csv"):
        old_file.unlink()

    all_teams = list(dict.fromkeys(r["team"] for r in rules["precedence_rules"]))

    if lifecycle_df.empty or clean_leads_df.empty:
        merged = pd.DataFrame(columns=QUEUE_COLUMNS)
    else:
        leads_meta = clean_leads_df[["lead_id", "first_name", "last_name", "company", "email", "phone"]].copy()
        leads_meta["name"] = (
            leads_meta["first_name"].fillna("") + " " + leads_meta["last_name"].fillna("")
        ).str.strip()
        merged = lifecycle_df.merge(
            leads_meta[["lead_id", "name", "company", "email", "phone"]],
            on="lead_id",
            how="left",
        )
        merged["as_of_date"] = merged["as_of_date"].map(lambda d: d.isoformat() if isinstance(d, date) else str(d))

    written: dict[str, Path] = {}
    for team in all_teams:
        fname = f"{slugify_team_name(team)}.csv"
        fpath = queues_dir / fname
        team_df = merged[merged["team"] == team].copy() if not merged.empty else pd.DataFrame(columns=QUEUE_COLUMNS)
        if not team_df.empty:
            team_df = team_df.sort_values(
                ["queue_rank", "lead_id"],
                ascending=[True, True],
                kind="mergesort",
            )
        team_df = team_df[QUEUE_COLUMNS]
        team_df.to_csv(fpath, index=False, lineterminator="\n", encoding="utf-8")
        written[team] = fpath

    # Write rejects.csv deterministically
    rejects_path = out_dir / "rejects.csv"
    if rejects_df.empty:
        rej_out = pd.DataFrame(columns=REJECT_TABLE_COLUMNS)
    else:
        rej_out = rejects_df.copy()
        rej_out["_row_num"] = rej_out["source_row_id"].astype(int)
        rej_out = rej_out.sort_values(
            ["source_file", "_row_num", "reason_code"],
            kind="mergesort",
        ).drop(columns=["_row_num"])
        rej_out["as_of_date"] = rej_out["as_of_date"].map(lambda d: d.isoformat() if isinstance(d, date) else str(d))
        rej_out = rej_out[REJECT_TABLE_COLUMNS]
    rej_out.to_csv(rejects_path, index=False, lineterminator="\n", encoding="utf-8")
    written["_rejects"] = rejects_path
    dq_impact_path = out_dir / "dq_impact.csv"
    write_dq_impact(rej_out, dq_impact_path)
    written["_dq_impact"] = dq_impact_path
    return written


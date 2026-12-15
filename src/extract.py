"""Extract raw CSV files into DataFrames and load DuckDB stg_* tables."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from src.logging_utils import RunTracker

EXPECTED_TABLES: dict[str, tuple[str, list[str]]] = {
    "leads": (
        "leads.csv",
        [
            "lead_id",
            "first_name",
            "last_name",
            "email",
            "phone",
            "company",
            "company_size",
            "industry",
            "country",
            "source",
            "lead_status",
            "created_date",
            "owner",
        ],
    ),
    "activities": (
        "activities.csv",
        ["activity_id", "lead_id", "activity_type", "activity_date"],
    ),
    "opportunities": (
        "opportunities.csv",
        ["opp_id", "lead_id", "stage", "amount", "close_date"],
    ),
    "orders": (
        "orders.csv",
        ["order_id", "lead_id", "order_date", "amount", "contract_end_date"],
    ),
    "tickets": (
        "tickets.csv",
        ["ticket_id", "lead_id", "opened_date", "status", "severity"],
    ),
}


def read_raw_csv(path: Path, expected_columns: list[str]) -> pd.DataFrame:
    """Read a raw CSV strictly as strings with BOM handling and zero NA coercion.

    Adds:
      - source_file: CSV filename
      - source_row_id: 1-based physical CSV line number (first data row = 2)
    """
    if not path.exists():
        raise FileNotFoundError(f"Required raw CSV not found: {path}")

    if path.stat().st_size == 0:
        df = pd.DataFrame(columns=expected_columns)
    else:
        df = pd.read_csv(
            path,
            dtype=str,
            keep_default_na=False,
            na_filter=False,
            encoding="utf-8-sig",
        )
        missing_cols = [c for c in expected_columns if c not in df.columns]
        if missing_cols:
            raise ValueError(f"CSV {path.name} missing expected columns: {missing_cols}")

    df = df.copy()
    df["source_file"] = path.name
    df["source_row_id"] = [str(i) for i in range(2, len(df) + 2)]
    return df


def extract_all(raw_dir: Path, tracker: RunTracker | None = None) -> dict[str, pd.DataFrame]:
    """Extract all five CRM CSVs into raw string DataFrames."""
    frames: dict[str, pd.DataFrame] = {}
    for table_key, (filename, cols) in EXPECTED_TABLES.items():
        df = read_raw_csv(raw_dir / filename, cols)
        frames[table_key] = df
        if tracker is not None:
            tracker.log_stage(f"extract_{table_key}", rows_in=len(df), rows_out=len(df), rows_rejected=0)
    return frames


def load_staging(
    con: duckdb.DuckDBPyConnection,
    frames: dict[str, pd.DataFrame],
    as_of: date,
) -> None:
    """Load extracted DataFrames into stg_* tables idempotently for as_of_date."""
    for table_key, (_, raw_cols) in EXPECTED_TABLES.items():
        stg_table = f"stg_{table_key}"
        con.execute(f"DELETE FROM {stg_table} WHERE as_of_date = ?", [as_of])
        df = frames[table_key]
        if df.empty:
            continue
        stg_df = df[raw_cols].copy()
        stg_df["as_of_date"] = as_of
        con.register("_tmp_stg", stg_df)
        con.execute(f"INSERT INTO {stg_table} SELECT * FROM _tmp_stg")
        con.unregister("_tmp_stg")

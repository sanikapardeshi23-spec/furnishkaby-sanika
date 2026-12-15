"""Tests for threshold sensitivity sweep (src/sensitivity.py)."""

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from src.pipeline import run_pipeline
from src.sensitivity import compute_fragility_summary, run_sensitivity_sweep

AS_OF = date(2026, 11, 16)


def test_sensitivity_sweep_preserves_db_and_matches_baseline(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "sens.duckdb"
    out_dir = tmp_path / "out"
    run_pipeline(
        as_of=AS_OF,
        db_path=db_path,
        out_dir=out_dir,
        rules_path=root / "config" / "rules.yaml",
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )

    con = duckdb.connect(str(db_path), read_only=True)
    before_lc = con.execute("SELECT * FROM lead_lifecycle ORDER BY lead_id").df()
    con.close()

    sens_csv = out_dir / "sensitivity.csv"
    sens_df, fragility = run_sensitivity_sweep(
        as_of=AS_OF,
        rules_path=root / "config" / "rules.yaml",
        db_path=db_path,
        out_path=sens_csv,
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )
    assert sens_csv.exists()
    assert list(sens_df.columns) == ["parameter", "value", "stage", "lead_count"]
    assert b"\r\n" not in sens_csv.read_bytes()

    # Baseline sql_threshold=60 matches SQL=54, MQL=3; sql_threshold=70 matches SQL=45, MQL=12 (9 moved)
    sql60 = sens_df[(sens_df["parameter"] == "sql_threshold") & (sens_df["value"] == 60)].set_index("stage")["lead_count"].to_dict()
    sql70 = sens_df[(sens_df["parameter"] == "sql_threshold") & (sens_df["value"] == 70)].set_index("stage")["lead_count"].to_dict()
    assert sql60["SQL"] == 54 and sql60["MQL"] == 3
    assert sql70["SQL"] == 45 and sql70["MQL"] == 12
    assert len(fragility) > 0

    # Database untouched
    con = duckdb.connect(str(db_path), read_only=True)
    after_lc = con.execute("SELECT * FROM lead_lifecycle ORDER BY lead_id").df()
    con.close()
    assert before_lc.equals(after_lc)


def test_fragility_summary_picks_highest_per_unit():
    df = pd.DataFrame([
        {"parameter": "sql_threshold", "value": 50, "stage": "SQL", "lead_count": 60},
        {"parameter": "sql_threshold", "value": 50, "stage": "MQL", "lead_count": 10},
        {"parameter": "sql_threshold", "value": 60, "stage": "SQL", "lead_count": 50},
        {"parameter": "sql_threshold", "value": 60, "stage": "MQL", "lead_count": 20},
        {"parameter": "sql_threshold", "value": 70, "stage": "SQL", "lead_count": 48},
        {"parameter": "sql_threshold", "value": 70, "stage": "MQL", "lead_count": 22},
    ])
    frag = compute_fragility_summary(df)
    assert frag[0]["from_value"] == 50 and frag[0]["to_value"] == 60
    assert frag[0]["leads_moved"] == 10 and frag[0]["leads_per_unit"] == 1.0


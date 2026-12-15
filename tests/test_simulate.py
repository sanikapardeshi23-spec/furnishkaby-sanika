"""Tests for Step 4 rule-change impact simulator (src/simulate.py)."""

from datetime import date
from pathlib import Path

import duckdb

from src.pipeline import run_pipeline
from src.simulate import simulate_rule_change

AS_OF = date(2026, 11, 16)


def test_simulate_sql_threshold_60_to_70_preserves_history(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "sim.duckdb"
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
    before_lc = con.execute("SELECT * FROM lead_lifecycle WHERE rules_version = 'v1.0' ORDER BY lead_id").df()
    con.close()

    impact_df, summary = simulate_rule_change(
        as_of=AS_OF,
        from_rules_path=root / "config" / "rules.yaml",
        to_rules_path=root / "config" / "rules_v1_1.yaml",
        db_path=db_path,
        out_dir=out_dir,
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )

    # Every moved lead must be SQL -> MQL with score in 60..69 and non-Qualified status
    assert len(impact_df) > 0
    assert (impact_df["old_stage"] == "SQL").all()
    assert (impact_df["new_stage"] == "MQL").all()
    assert summary == {"SQL -> MQL": len(impact_df)}
    assert (out_dir / "rule_change_impact.csv").exists()

    con = duckdb.connect(str(db_path), read_only=True)
    after_lc = con.execute("SELECT * FROM lead_lifecycle WHERE rules_version = 'v1.0' ORDER BY lead_id").df()
    # Check moved leads have score in 60..69 and status != Qualified
    moved_meta = con.execute(
        """
        SELECT l.lead_id, ll.score, l.lead_status
        FROM rule_change_impact i
        JOIN clean_leads l ON i.lead_id = l.lead_id AND i.as_of_date = l.as_of_date
        JOIN lead_lifecycle ll ON i.lead_id = ll.lead_id AND ll.rules_version = 'v1.0'
        """
    ).fetchall()
    con.close()

    assert before_lc.equals(after_lc)
    for _, sc, st in moved_meta:
        assert 60 <= sc < 70
        assert st != "Qualified"


def test_simulate_identical_rules_gives_zero_changes(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "same.duckdb"
    out_dir = tmp_path / "out"
    impact_df, summary = simulate_rule_change(
        as_of=AS_OF,
        from_rules_path=root / "config" / "rules.yaml",
        to_rules_path=root / "config" / "rules.yaml",
        db_path=db_path,
        out_dir=out_dir,
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )
    assert len(impact_df) == 0
    assert summary == {}

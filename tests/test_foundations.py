"""Tests for Step 1 foundation modules (config, logging, db, deterministic run_id)."""

from datetime import date
from pathlib import Path

import pytest

from src.config import ConfigError, load_rules
from src.db import get_connection, init_schema
from src.logging_utils import RunTracker
from src.pipeline import compute_run_id


def test_load_valid_rules():
    root = Path(__file__).resolve().parent.parent
    rules = load_rules(root / "config" / "rules.yaml")
    assert rules["rules_version"] == "v1.0"
    assert len(rules["precedence_rules"]) == 14


def test_load_rules_fails_on_missing_key(tmp_path: Path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("rules_version: v1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Missing required config keys"):
        load_rules(bad)


def test_db_init_schema_idempotent(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    db_file = tmp_path / "test.duckdb"
    con = get_connection(db_file)
    try:
        init_schema(con, root / "sql" / "schema.sql")
        init_schema(con, root / "sql" / "schema.sql")
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        assert "lead_lifecycle" in tables
        assert "lead_decision_trace" in tables
    finally:
        con.close()


def test_compute_run_id_is_deterministic(tmp_path: Path):
    (tmp_path / "leads.csv").write_text("lead_id\nL1\n", encoding="utf-8")
    r1 = compute_run_id(date(2026, 11, 16), "v1.0", tmp_path)
    r2 = compute_run_id(date(2026, 11, 16), "v1.0", tmp_path)
    assert r1 == r2
    assert r1.startswith("run_20261116_v1.0_")


def test_run_tracker_logs_counts():
    tracker = RunTracker("run_test", date(2026, 11, 16))
    tracker.log_stage("extract_leads", rows_in=10, rows_out=10, rows_rejected=0)
    recs = tracker.to_records()
    assert len(recs) == 1
    assert recs[0]["rows_in"] == 10
    assert recs[0]["rows_out"] == 10

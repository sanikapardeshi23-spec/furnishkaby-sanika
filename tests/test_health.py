"""Tests for Step 5 run health drift check and Step 6 snapshots."""

from datetime import date
from pathlib import Path

import duckdb

from src.config import load_rules
from src.db import get_connection, init_schema
from src.health import evaluate_health_against_baseline
from src.pipeline import run_pipeline

AS_OF = date(2026, 11, 16)


def _rules():
    root = Path(__file__).resolve().parent.parent
    return load_rules(root / "config" / "rules.yaml")


def test_health_no_baseline_small_drift_and_large_drift():
    rules = _rules()
    curr = {"clean_lead_count": 240.0, "reject_rate_pct": 2.24, "stage_mix_pct_SQL": 22.5}

    # 1. First run -> NO_BASELINE
    h0 = evaluate_health_against_baseline(as_of=AS_OF, current_metrics=curr, baseline_metrics=None, rules=rules)
    assert (h0["flag"] == "NO_BASELINE").all()

    # 2. Small drift -> OK
    prev_ok = {"clean_lead_count": 230.0, "reject_rate_pct": 2.0, "stage_mix_pct_SQL": 20.0}
    h1 = evaluate_health_against_baseline(as_of=date(2026, 11, 17), current_metrics=curr, baseline_metrics=prev_ok, rules=rules)
    assert (h1["flag"] == "OK").all()

    # 3. Large drift -> WARN (clean_lead_count dropped >25%, reject_rate > 10%, mix shifted >15pp)
    curr_bad = {"clean_lead_count": 100.0, "reject_rate_pct": 14.0, "stage_mix_pct_SQL": 45.0}
    h2 = evaluate_health_against_baseline(as_of=date(2026, 11, 18), current_metrics=curr_bad, baseline_metrics=curr, rules=rules)
    assert (h2["flag"] == "WARN").all()


def test_health_same_date_rerun_does_not_compare_to_self(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "h.duckdb"
    out_dir = tmp_path / "out"

    run_pipeline(
        as_of=AS_OF,
        db_path=db_path,
        out_dir=out_dir,
        rules_path=root / "config" / "rules.yaml",
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )
    # Second run on same as_of must STILL show NO_BASELINE (never compares against itself)
    run_pipeline(
        as_of=AS_OF,
        db_path=db_path,
        out_dir=out_dir,
        rules_path=root / "config" / "rules.yaml",
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )
    con = duckdb.connect(str(db_path), read_only=True)
    flags = set(r[0] for r in con.execute("SELECT DISTINCT flag FROM run_health WHERE as_of_date = ?", [AS_OF]).fetchall())
    snap_cnt = con.execute("SELECT COUNT(*) FROM lead_lifecycle_snapshot WHERE as_of_date = ?", [AS_OF]).fetchone()[0]
    con.close()
    assert flags == {"NO_BASELINE"}
    assert snap_cnt == 240


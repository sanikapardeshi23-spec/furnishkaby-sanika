"""End-to-end integration tests for Steps 7 & 8 (idempotency, determinism, empty inputs)."""

import hashlib
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from src.extract import EXPECTED_TABLES
from src.pipeline import run_pipeline

AS_OF = date(2026, 11, 16)


def _hash_dir_csvs(out_dir: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for p in sorted(out_dir.rglob("*.csv")):
        rel = str(p.relative_to(out_dir))
        hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return hashes


def _table_counts(db_path: Path) -> dict[str, int]:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
        return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in sorted(tables)}
    finally:
        con.close()


def test_end_to_end_real_data_and_idempotency(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "crm.duckdb"
    out_dir = tmp_path / "out"
    stale = out_dir / "queues" / "stale_team.csv"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text("old", encoding="utf-8")

    # Run 1
    res1 = run_pipeline(
        as_of=AS_OF,
        db_path=db_path,
        out_dir=out_dir,
        rules_path=root / "config" / "rules.yaml",
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )
    assert not stale.exists()
    counts1 = _table_counts(db_path)
    hashes1 = _hash_dir_csvs(out_dir)

    # Reconciliation & routing invariants
    assert counts1["clean_leads"] == 240
    assert counts1["lead_lifecycle"] == 240
    assert counts1["lead_decision_trace"] == 240 * 14
    assert counts1["rejects"] == 33  # 9 leads + 4 future acts + 6 dup acts + 11 orphan acts + 2 orphan orders + 1 orphan ticket

    # Every team defined in rules.yaml gets a queue CSV (even 0-lead RevOps)
    assert len(list((out_dir / "queues").glob("*.csv"))) == 11
    assert (out_dir / "queues" / "revops_manual_review.csv").exists()

    # Rejects file has non-empty reason_code and raw_record
    rej_df = pd.read_csv(out_dir / "rejects.csv", dtype=str, keep_default_na=False)
    assert len(rej_df) == 33
    assert (rej_df["reason_code"] != "").all()

    # Run 2 (idempotency)
    res2 = run_pipeline(
        as_of=AS_OF,
        db_path=db_path,
        out_dir=out_dir,
        rules_path=root / "config" / "rules.yaml",
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )
    assert res1["run_id"] == res2["run_id"]
    assert _table_counts(db_path) == counts1
    assert _hash_dir_csvs(out_dir) == hashes1


def test_determinism_across_independent_outputs(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    out_a = tmp_path / "out_a"
    out_b = tmp_path / "out_b"

    run_pipeline(
        as_of=AS_OF,
        db_path=tmp_path / "a.duckdb",
        out_dir=out_a,
        rules_path=root / "config" / "rules.yaml",
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )
    run_pipeline(
        as_of=AS_OF,
        db_path=tmp_path / "b.duckdb",
        out_dir=out_b,
        rules_path=root / "config" / "rules.yaml",
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )
    assert _hash_dir_csvs(out_a) == _hash_dir_csvs(out_b)


def test_empty_input_handling(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    empty_raw = tmp_path / "raw"
    empty_raw.mkdir()
    for _, (fname, cols) in EXPECTED_TABLES.items():
        (empty_raw / fname).write_text(",".join(cols) + "\n", encoding="utf-8")

    out_dir = tmp_path / "out"
    db_path = tmp_path / "empty.duckdb"
    res = run_pipeline(
        as_of=AS_OF,
        db_path=db_path,
        out_dir=out_dir,
        rules_path=root / "config" / "rules.yaml",
        raw_dir=empty_raw,
        schema_path=root / "sql" / "schema.sql",
    )
    assert len(res["lifecycle_df"]) == 0
    assert len(list((out_dir / "queues").glob("*.csv"))) == 11
    assert (out_dir / "rejects.csv").exists()

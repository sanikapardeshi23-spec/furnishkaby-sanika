"""Tests for Step 2 extract module."""

from datetime import date
from pathlib import Path

import pytest

from src.db import get_connection, init_schema
from src.extract import EXPECTED_TABLES, extract_all, load_staging, read_raw_csv


def test_read_raw_csv_handles_bom_and_preserves_strings(tmp_path: Path):
    csv_path = tmp_path / "orders.csv"
    csv_path.write_bytes(
        b"\xef\xbb\xbforder_id,lead_id,order_date,amount,contract_end_date\n"
        b'O1,L1,2026-01-01,"$60,000",2027-01-01\n'
        b"O2,L2,2026-01-02,NA,2027-01-02\n"
    )
    df = read_raw_csv(csv_path, EXPECTED_TABLES["orders"][1])
    assert len(df) == 2
    assert df.loc[0, "amount"] == "$60,000"
    assert df.loc[1, "amount"] == "NA"
    assert df.loc[0, "source_file"] == "orders.csv"
    assert df.loc[0, "source_row_id"] == "2"
    assert df.loc[1, "source_row_id"] == "3"


def test_read_raw_csv_empty_and_missing(tmp_path: Path):
    empty_file = tmp_path / "tickets.csv"
    empty_file.write_text("ticket_id,lead_id,opened_date,status,severity\n", encoding="utf-8")
    df = read_raw_csv(empty_file, EXPECTED_TABLES["tickets"][1])
    assert len(df) == 0

    with pytest.raises(FileNotFoundError):
        read_raw_csv(tmp_path / "missing.csv", EXPECTED_TABLES["tickets"][1])


def test_extract_real_raw_and_load_staging_idempotent(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    frames = extract_all(root / "data" / "raw")
    assert len(frames["leads"]) == 259
    assert len(frames["activities"]) == 963
    assert len(frames["opportunities"]) == 99
    assert len(frames["orders"]) == 68
    assert len(frames["tickets"]) == 82

    con = get_connection(tmp_path / "stg.duckdb")
    try:
        init_schema(con, root / "sql" / "schema.sql")
        as_of = date(2026, 11, 16)
        load_staging(con, frames, as_of)
        load_staging(con, frames, as_of)
        count = con.execute("SELECT COUNT(*) FROM stg_leads WHERE as_of_date = ?", [as_of]).fetchone()[0]
        assert count == 259
    finally:
        con.close()

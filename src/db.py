"""DuckDB connection and idempotent schema initialization."""

from __future__ import annotations

from pathlib import Path

import duckdb


def get_connection(db_path: Path) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection, creating parent directories if needed."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(db_path))


def init_schema(con: duckdb.DuckDBPyConnection, schema_path: Path) -> None:
    """Apply sql/schema.sql idempotently (CREATE TABLE IF NOT EXISTS)."""
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema DDL not found: {schema_path}")
    ddl = schema_path.read_text(encoding="utf-8")
    con.execute(ddl)

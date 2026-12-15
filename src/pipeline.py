"""CLI entry point and deterministic orchestrator for CRM Lifecycle ETL."""

from __future__ import annotations

import argparse
import hashlib
from datetime import date
from pathlib import Path


RAW_FILENAMES = (
    "leads.csv",
    "activities.csv",
    "opportunities.csv",
    "orders.csv",
    "tickets.csv",
)


def compute_run_id(as_of: date, rules_version: str, raw_dir: Path) -> str:
    """Compute a deterministic run_id from as_of + rules_version + input checksums.

    Never reads the system clock so re-runs on identical inputs share the same key.
    """
    hasher = hashlib.sha256()
    hasher.update(as_of.isoformat().encode("utf-8"))
    hasher.update(b"|")
    hasher.update(rules_version.encode("utf-8"))
    for fname in RAW_FILENAMES:
        fpath = raw_dir / fname
        hasher.update(b"|")
        hasher.update(fname.encode("utf-8"))
        if fpath.exists():
            hasher.update(fpath.read_bytes())
    return f"run_{as_of.strftime('%Y%m%d')}_{rules_version}_{hasher.hexdigest()[:10]}"


def build_arg_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser."""
    parser = argparse.ArgumentParser(description="CRM Lifecycle ETL pipeline.")
    parser.add_argument(
        "--as-of",
        required=True,
        help="Reference 'today' date in YYYY-MM-DD format (required, never read from clock).",
    )
    parser.add_argument(
        "--db",
        default="output/crm.duckdb",
        help="Path to DuckDB warehouse file (default: output/crm.duckdb).",
    )
    parser.add_argument(
        "--out",
        default="output",
        help="Output directory for queues and rejects (default: output).",
    )
    parser.add_argument(
        "--rules",
        default="config/rules.yaml",
        help="Path to rules YAML configuration (default: config/rules.yaml).",
    )
    parser.add_argument(
        "--raw-dir",
        default="data/raw",
        help="Directory containing raw CSV extracts (default: data/raw).",
    )
    return parser


def main() -> None:
    """CLI entrypoint (expanded step-by-step across Phase 3)."""
    from src.config import load_rules
    from src.db import get_connection, init_schema
    from src.logging_utils import RunTracker, get_logger

    args = build_arg_parser().parse_args()
    as_of = date.fromisoformat(args.as_of)

    project_root = Path(__file__).resolve().parent.parent
    rules_path = Path(args.rules) if Path(args.rules).is_absolute() else project_root / args.rules
    raw_dir = Path(args.raw_dir) if Path(args.raw_dir).is_absolute() else project_root / args.raw_dir
    db_path = Path(args.db) if Path(args.db).is_absolute() else project_root / args.db
    schema_path = project_root / "sql" / "schema.sql"

    rules = load_rules(rules_path)
    run_id = compute_run_id(as_of, rules["rules_version"], raw_dir)
    logger = get_logger()
    tracker = RunTracker(run_id=run_id, as_of_date=as_of, logger=logger)

    con = get_connection(db_path)
    try:
        init_schema(con, schema_path)
        tracker.log_stage("init", rows_in=0, rows_out=0, rows_rejected=0)
    finally:
        con.close()


if __name__ == "__main__":
    main()

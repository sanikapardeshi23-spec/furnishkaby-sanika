"""CLI entry point and deterministic orchestrator for CRM Lifecycle ETL."""

from __future__ import annotations

import argparse
import hashlib
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from src.clean import clean_all
from src.config import load_rules
from src.db import get_connection, init_schema
from src.dedupe import dedupe_and_repoint_all
from src.extract import extract_all, load_staging
from src.health import record_run_health
from src.load import load_warehouse, write_queues_and_rejects
from src.logging_utils import RunTracker, get_logger
from src.ranking import rank_queues
from src.rules import classify_all
from src.score import score_all_leads
from src.trust import score_trust_all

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


def run_pipeline(
    *,
    as_of: date,
    db_path: Path,
    out_dir: Path,
    rules_path: Path,
    raw_dir: Path,
    schema_path: Path,
) -> dict[str, Any]:
    """Execute the full Extract -> Clean -> Dedupe -> Score -> Route -> Load pipeline."""
    rules = load_rules(rules_path)
    rules_version = rules["rules_version"]
    run_id = compute_run_id(as_of, rules_version, raw_dir)
    logger = get_logger()
    tracker = RunTracker(run_id=run_id, as_of_date=as_of, logger=logger)

    logger.info("Starting CRM Lifecycle ETL run_id=%s as_of=%s rules=%s", run_id, as_of.isoformat(), rules_version)

    raw_frames = extract_all(raw_dir, tracker=tracker)
    cleaned_frames, clean_rejects = clean_all(raw_frames, rules, as_of, tracker=tracker)
    final_frames, lead_id_map, child_rejects = dedupe_and_repoint_all(cleaned_frames, as_of, tracker=tracker)

    all_rejects_parts = [df for df in (clean_rejects, child_rejects) if not df.empty]
    rejects_df = pd.concat(all_rejects_parts, ignore_index=True) if all_rejects_parts else pd.DataFrame(
        columns=["source_file", "source_row_id", "pk_id", "reason_code", "reason_text", "raw_record", "as_of_date"]
    )

    final_frames["leads"] = score_trust_all(final_frames, lead_id_map, rejects_df, rules)
    scores_df = score_all_leads(final_frames["leads"], final_frames["activities"], rules, as_of, tracker=tracker)
    lifecycle_df, trace_df = classify_all(final_frames, scores_df, rules, as_of, tracker=tracker)
    lifecycle_df = rank_queues(lifecycle_df, final_frames, trace_df, rules, as_of)

    con = get_connection(db_path)
    try:
        init_schema(con, schema_path)
        load_staging(con, raw_frames, as_of)
        load_warehouse(
            con,
            clean_frames=final_frames,
            lead_id_map=lead_id_map,
            scores_df=scores_df,
            lifecycle_df=lifecycle_df,
            trace_df=trace_df,
            rejects_df=rejects_df,
            tracker=tracker,
            as_of=as_of,
            rules_version=rules_version,
        )
        health_df = record_run_health(
            con,
            as_of=as_of,
            raw_frames=raw_frames,
            lead_id_map=lead_id_map,
            lifecycle_df=lifecycle_df,
            rejects_df=rejects_df,
            rules=rules,
        )
    finally:
        con.close()

    written_files = write_queues_and_rejects(
        out_dir=out_dir,
        clean_leads_df=final_frames["leads"],
        lifecycle_df=lifecycle_df,
        rejects_df=rejects_df,
        rules=rules,
        as_of=as_of,
    )

    return {
        "run_id": run_id,
        "as_of": as_of,
        "rules_version": rules_version,
        "raw_frames": raw_frames,
        "final_frames": final_frames,
        "lead_id_map": lead_id_map,
        "scores_df": scores_df,
        "lifecycle_df": lifecycle_df,
        "trace_df": trace_df,
        "rejects_df": rejects_df,
        "written_files": written_files,
        "metrics": tracker.to_records(),
    }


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
    """CLI entrypoint."""
    args = build_arg_parser().parse_args()
    as_of = date.fromisoformat(args.as_of)

    project_root = Path(__file__).resolve().parent.parent
    rules_path = Path(args.rules) if Path(args.rules).is_absolute() else project_root / args.rules
    raw_dir = Path(args.raw_dir) if Path(args.raw_dir).is_absolute() else project_root / args.raw_dir
    db_path = Path(args.db) if Path(args.db).is_absolute() else project_root / args.db
    out_dir = Path(args.out) if Path(args.out).is_absolute() else project_root / args.out
    schema_path = project_root / "sql" / "schema.sql"

    run_pipeline(
        as_of=as_of,
        db_path=db_path,
        out_dir=out_dir,
        rules_path=rules_path,
        raw_dir=raw_dir,
        schema_path=schema_path,
    )


if __name__ == "__main__":
    main()

"""Non-destructive rule-change impact simulator (Step 4).

Evaluates two rules configurations (e.g., v1.0 vs v1.1 with sql_threshold
60 -> 70) on the same clean data without modifying existing lead_lifecycle
history, writes rows to rule_change_impact and output/rule_change_impact.csv,
and prints stage/team transition counts.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.clean import clean_all
from src.config import load_rules
from src.db import get_connection, init_schema
from src.dedupe import dedupe_and_repoint_all
from src.extract import extract_all
from src.rules import classify_all
from src.score import score_all_leads
from src.trust import score_trust_all

IMPACT_COLUMNS = [
    "as_of_date",
    "from_version",
    "to_version",
    "lead_id",
    "old_stage",
    "new_stage",
    "old_team",
    "new_team",
]


def _load_clean_frames_from_db(con: duckdb.DuckDBPyConnection, as_of: date) -> dict[str, pd.DataFrame] | None:
    """Load clean_* tables for as_of_date from DuckDB if already populated."""
    count = con.execute("SELECT COUNT(*) FROM clean_leads WHERE as_of_date = ?", [as_of]).fetchone()[0]
    if count == 0:
        return None
    frames: dict[str, pd.DataFrame] = {}
    for key, tbl in [
        ("leads", "clean_leads"),
        ("activities", "clean_activities"),
        ("opportunities", "clean_opportunities"),
        ("orders", "clean_orders"),
        ("tickets", "clean_tickets"),
    ]:
        df = con.execute(f"SELECT * FROM {tbl} WHERE as_of_date = ?", [as_of]).df()
        for col in ("created_date", "first_seen_date", "activity_date", "close_date", "order_date", "contract_end_date", "opened_date"):
            if col in df.columns and not df.empty:
                df[col] = pd.to_datetime(df[col]).dt.date
        frames[key] = df
    return frames


def simulate_rule_change(
    *,
    as_of: date,
    from_rules_path: Path,
    to_rules_path: Path,
    db_path: Path,
    out_dir: Path,
    raw_dir: Path,
    schema_path: Path,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Compare baseline and candidate rulesets and persist rule_change_impact."""
    from_rules = load_rules(from_rules_path)
    to_rules = load_rules(to_rules_path)
    from_ver = from_rules["rules_version"]
    to_ver = to_rules["rules_version"]

    con = get_connection(db_path)
    try:
        init_schema(con, schema_path)
        clean_frames = _load_clean_frames_from_db(con, as_of)
        if clean_frames is None:
            raw = extract_all(raw_dir)
            cleaned, c_rej = clean_all(raw, from_rules, as_of)
            clean_frames, id_map, ch_rej = dedupe_and_repoint_all(cleaned, as_of)
            all_rej = pd.concat([d for d in (c_rej, ch_rej) if not d.empty], ignore_index=True) if (not c_rej.empty or not ch_rej.empty) else pd.DataFrame()
            clean_frames["leads"] = score_trust_all(clean_frames, id_map, all_rej, from_rules)

        scores_from = score_all_leads(clean_frames["leads"], clean_frames["activities"], from_rules, as_of)
        lc_from, _ = classify_all(clean_frames, scores_from, from_rules, as_of)

        scores_to = score_all_leads(clean_frames["leads"], clean_frames["activities"], to_rules, as_of)
        lc_to, _ = classify_all(clean_frames, scores_to, to_rules, as_of)

        merged = lc_from[["lead_id", "stage", "team"]].merge(
            lc_to[["lead_id", "stage", "team"]],
            on="lead_id",
            suffixes=("_old", "_new"),
        )
        changed = merged[
            (merged["stage_old"] != merged["stage_new"]) | (merged["team_old"] != merged["team_new"])
        ].sort_values("lead_id", kind="mergesort")

        impact_rows: list[dict[str, Any]] = []
        transitions: Counter[str] = Counter()
        for _, r in changed.iterrows():
            impact_rows.append(
                {
                    "as_of_date": as_of,
                    "from_version": from_ver,
                    "to_version": to_ver,
                    "lead_id": r["lead_id"],
                    "old_stage": r["stage_old"],
                    "new_stage": r["stage_new"],
                    "old_team": r["team_old"],
                    "new_team": r["team_new"],
                }
            )
            transitions[f"{r['stage_old']} -> {r['stage_new']}"] += 1

        impact_df = pd.DataFrame(impact_rows, columns=IMPACT_COLUMNS)

        con.execute("BEGIN TRANSACTION")
        try:
            con.execute(
                "DELETE FROM rule_change_impact WHERE as_of_date = ? AND from_version = ? AND to_version = ?",
                [as_of, from_ver, to_ver],
            )
            if not impact_df.empty:
                con.register("_tmp_impact", impact_df)
                con.execute("INSERT INTO rule_change_impact SELECT * FROM _tmp_impact")
                con.unregister("_tmp_impact")
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()

    out_dir.mkdir(parents=True, exist_ok=True)
    csv_out = impact_df.copy()
    if not csv_out.empty:
        csv_out["as_of_date"] = csv_out["as_of_date"].map(lambda d: d.isoformat() if isinstance(d, date) else str(d))
    csv_out.to_csv(out_dir / "rule_change_impact.csv", index=False, lineterminator="\n", encoding="utf-8")

    return impact_df, dict(sorted(transitions.items()))


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate lifecycle impact between two rules.yaml versions.")
    parser.add_argument("--as-of", default="2026-11-16", help="Reference date YYYY-MM-DD.")
    parser.add_argument("--from-rules", default="config/rules.yaml", help="Baseline rules YAML.")
    parser.add_argument("--to-rules", default="config/rules_v1_1.yaml", help="Candidate rules YAML.")
    parser.add_argument("--db", default="output/crm.duckdb", help="DuckDB file path.")
    parser.add_argument("--out", default="output", help="Output directory.")
    parser.add_argument("--raw-dir", default="data/raw", help="Raw CSV directory fallback.")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    resolve = lambda p: Path(p) if Path(p).is_absolute() else root / p
    as_of = date.fromisoformat(args.as_of)

    impact_df, summary = simulate_rule_change(
        as_of=as_of,
        from_rules_path=resolve(args.from_rules),
        to_rules_path=resolve(args.to_rules),
        db_path=resolve(args.db),
        out_dir=resolve(args.out),
        raw_dir=resolve(args.raw_dir),
        schema_path=root / "sql" / "schema.sql",
    )
    print(f"Simulation complete ({len(impact_df)} leads changed). Transitions: {summary}")


if __name__ == "__main__":
    main()

"""Threshold sensitivity sweep for sql_threshold and mql_threshold (Differentiator 1).

Evaluates classification purely in memory across the threshold lists configured
in config/rules.yaml WITHOUT overwriting any warehouse results or queues.
Outputs output/sensitivity.csv (parameter, value, stage, lead_count) and
computes a fragility summary showing which interval moves the most leads per
unit threshold change.
"""

from __future__ import annotations

import argparse
import copy
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from src.clean import clean_all
from src.config import load_rules
from src.db import get_connection, init_schema
from src.dedupe import dedupe_and_repoint_all
from src.extract import extract_all
from src.rules import classify_all
from src.score import score_all_leads
from src.simulate import _load_clean_frames_from_db
from src.trust import score_trust_all

SENSITIVITY_COLUMNS = ["parameter", "value", "stage", "lead_count"]


def compute_fragility_summary(sensitivity_df: pd.DataFrame) -> list[dict[str, Any]]:
    """Compute leads moved per unit threshold step for each swept parameter."""
    if sensitivity_df.empty:
        return []

    rows: list[dict[str, Any]] = []
    for param in sensitivity_df["parameter"].drop_duplicates().tolist():
        sub = sensitivity_df[sensitivity_df["parameter"] == param]
        vals = sorted(sub["value"].unique().tolist())
        stages = sorted(sub["stage"].unique().tolist())
        for i in range(len(vals) - 1):
            v1, v2 = int(vals[i]), int(vals[i + 1])
            step = v2 - v1
            if step <= 0:
                continue
            c1 = sub[sub["value"] == v1].set_index("stage")["lead_count"].to_dict()
            c2 = sub[sub["value"] == v2].set_index("stage")["lead_count"].to_dict()
            # Sum of |delta| across stages divided by 2 equals exact leads moved
            leads_moved = sum(abs(int(c2.get(s, 0)) - int(c1.get(s, 0))) for s in stages) // 2
            rows.append(
                {
                    "parameter": param,
                    "from_value": v1,
                    "to_value": v2,
                    "step_size": step,
                    "leads_moved": leads_moved,
                    "leads_per_unit": round(leads_moved / step, 3),
                }
            )
    rows.sort(key=lambda r: (-r["leads_per_unit"], -r["leads_moved"], r["parameter"], r["from_value"]))
    return rows


def run_sensitivity_sweep(
    *,
    as_of: date,
    rules_path: Path,
    db_path: Path,
    out_path: Path,
    raw_dir: Path,
    schema_path: Path,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Sweep sql_threshold and mql_threshold from rules.yaml without mutating DB."""
    base_rules = load_rules(rules_path)
    sweep_cfg = base_rules.get("sensitivity_sweep", {})
    sql_vals = sweep_cfg.get("sql_thresholds", [base_rules["sql_threshold"]])
    mql_vals = sweep_cfg.get("mql_thresholds", [base_rules["mql_threshold"]])

    con = get_connection(db_path)
    try:
        init_schema(con, schema_path)
        clean_frames = _load_clean_frames_from_db(con, as_of)
    finally:
        con.close()

    if clean_frames is None:
        raw = extract_all(raw_dir)
        cleaned, c_rej = clean_all(raw, base_rules, as_of)
        clean_frames, id_map, ch_rej = dedupe_and_repoint_all(cleaned, as_of)
        all_rej = (
            pd.concat([d for d in (c_rej, ch_rej) if not d.empty], ignore_index=True)
            if (not c_rej.empty or not ch_rej.empty)
            else pd.DataFrame()
        )
        clean_frames["leads"] = score_trust_all(clean_frames, id_map, all_rej, base_rules)

    scores_df = score_all_leads(clean_frames["leads"], clean_frames["activities"], base_rules, as_of)

    out_rows: list[dict[str, Any]] = []
    sweeps = [("sql_threshold", sql_vals), ("mql_threshold", mql_vals)]
    for param, values in sweeps:
        for val in sorted(set(int(v) for v in values)):
            cand_rules = copy.deepcopy(base_rules)
            cand_rules[param] = val
            if cand_rules["mql_threshold"] > cand_rules["sql_threshold"]:
                continue
            lc_df, _ = classify_all(clean_frames, scores_df, cand_rules, as_of)
            counts = lc_df["stage"].value_counts().to_dict()
            for stage in sorted(counts):
                out_rows.append(
                    {
                        "parameter": param,
                        "value": val,
                        "stage": stage,
                        "lead_count": int(counts[stage]),
                    }
                )

    sens_df = pd.DataFrame(out_rows, columns=SENSITIVITY_COLUMNS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sens_df.to_csv(out_path, index=False, lineterminator="\n", encoding="utf-8")

    fragility = compute_fragility_summary(sens_df)
    return sens_df, fragility


def main() -> None:
    parser = argparse.ArgumentParser(description="Run threshold sensitivity sweep without modifying warehouse.")
    parser.add_argument("--as-of", default="2026-11-16", help="Reference date YYYY-MM-DD.")
    parser.add_argument("--rules", default="config/rules.yaml", help="Rules YAML path.")
    parser.add_argument("--db", default="output/crm.duckdb", help="DuckDB file path.")
    parser.add_argument("--out", default="output/sensitivity.csv", help="Output sensitivity CSV path.")
    parser.add_argument("--raw-dir", default="data/raw", help="Raw CSV directory fallback.")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    resolve = lambda p: Path(p) if Path(p).is_absolute() else root / p
    _, fragility = run_sensitivity_sweep(
        as_of=date.fromisoformat(args.as_of),
        rules_path=resolve(args.rules),
        db_path=resolve(args.db),
        out_path=resolve(args.out),
        raw_dir=resolve(args.raw_dir),
        schema_path=root / "sql" / "schema.sql",
    )
    if fragility:
        top = fragility[0]
        print(
            f"Most fragile interval: {top['parameter']} {top['from_value']}->{top['to_value']} "
            f"({top['leads_moved']} leads moved, {top['leads_per_unit']}/unit)"
        )
    print(f"Wrote sensitivity sweep -> {resolve(args.out)}")


if __name__ == "__main__":
    main()


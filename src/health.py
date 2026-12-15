"""Run health drift check comparing current run against prior baseline (Step 5).

Computes row counts, reject rate, duplicate rate, and stage mix percentages,
compares them against the most recent run for a DIFFERENT as_of_date (never
comparing against itself on re-runs), flags drift exceeding config/rules.yaml
thresholds, and records NO_BASELINE when no prior run exists.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import duckdb
import pandas as pd

HEALTH_COLUMNS = [
    "as_of_date",
    "metric",
    "value",
    "previous_value",
    "drift_pct",
    "flag",
]


def compute_current_metrics(
    *,
    raw_frames: dict[str, pd.DataFrame],
    lead_id_map: pd.DataFrame,
    lifecycle_df: pd.DataFrame,
    rejects_df: pd.DataFrame,
) -> dict[str, float]:
    """Build deterministic metric dictionary for the current pipeline run."""
    total_raw = sum(len(df) for df in raw_frames.values())
    total_rejects = len(rejects_df)
    clean_leads = len(lifecycle_df)
    valid_before_dedupe = len(lead_id_map)
    merged_dups = int((~lead_id_map["is_survivor"]).sum()) if not lead_id_map.empty else 0

    metrics: dict[str, float] = {
        "clean_lead_count": float(clean_leads),
        "reject_rate_pct": round((100.0 * total_rejects / total_raw), 2) if total_raw > 0 else 0.0,
        "duplicate_rate_pct": round((100.0 * merged_dups / valid_before_dedupe), 2) if valid_before_dedupe > 0 else 0.0,
    }

    if clean_leads > 0:
        stage_counts = lifecycle_df["stage"].value_counts().to_dict()
        for stage in sorted(stage_counts):
            cnt = int(stage_counts[stage])
            metrics[f"stage_count_{stage}"] = float(cnt)
            metrics[f"stage_mix_pct_{stage}"] = round(100.0 * cnt / clean_leads, 2)
    return metrics


def evaluate_health_against_baseline(
    *,
    as_of: date,
    current_metrics: dict[str, float],
    baseline_metrics: dict[str, float] | None,
    rules: dict[str, Any],
) -> pd.DataFrame:
    """Compare current metrics vs baseline and return run_health DataFrame."""
    cfg = rules["run_health"]
    max_reject = float(cfg["max_reject_rate_pct"])
    max_mix_drift = float(cfg["max_stage_mix_drift_pct"])
    max_count_drift = float(cfg["max_row_count_drift_pct"])

    rows: list[dict[str, Any]] = []
    for metric in sorted(current_metrics):
        val = float(current_metrics[metric])
        if baseline_metrics is None or metric not in baseline_metrics:
            flag = "WARN" if (metric == "reject_rate_pct" and val > max_reject) else "NO_BASELINE"
            rows.append(
                {
                    "as_of_date": as_of,
                    "metric": metric,
                    "value": val,
                    "previous_value": None,
                    "drift_pct": None,
                    "flag": flag,
                }
            )
            continue

        prev = float(baseline_metrics[metric])
        is_pct_metric = metric.endswith("_pct") or metric.startswith("stage_mix_pct_")
        if is_pct_metric:
            drift = round(val - prev, 2)
            over = abs(drift) > max_mix_drift or (metric == "reject_rate_pct" and val > max_reject)
        else:
            drift = round(((val - prev) / prev) * 100.0, 2) if prev != 0 else (0.0 if val == 0 else 100.0)
            over = abs(drift) > max_count_drift

        rows.append(
            {
                "as_of_date": as_of,
                "metric": metric,
                "value": val,
                "previous_value": prev,
                "drift_pct": drift,
                "flag": "WARN" if over else "OK",
            }
        )

    return pd.DataFrame(rows, columns=HEALTH_COLUMNS)


def record_run_health(
    con: duckdb.DuckDBPyConnection,
    *,
    as_of: date,
    raw_frames: dict[str, pd.DataFrame],
    lead_id_map: pd.DataFrame,
    lifecycle_df: pd.DataFrame,
    rejects_df: pd.DataFrame,
    rules: dict[str, Any],
) -> pd.DataFrame:
    """Fetch most recent prior as_of_date baseline and write run_health idempotently."""
    prev_row = con.execute(
        "SELECT MAX(as_of_date) FROM run_health WHERE as_of_date < ?",
        [as_of],
    ).fetchone()
    prev_date = prev_row[0] if prev_row else None

    baseline: dict[str, float] | None = None
    if prev_date is not None:
        prev_rows = con.execute(
            "SELECT metric, value FROM run_health WHERE as_of_date = ?",
            [prev_date],
        ).fetchall()
        baseline = {m: float(v) for m, v in prev_rows}

    current_metrics = compute_current_metrics(
        raw_frames=raw_frames,
        lead_id_map=lead_id_map,
        lifecycle_df=lifecycle_df,
        rejects_df=rejects_df,
    )
    health_df = evaluate_health_against_baseline(
        as_of=as_of,
        current_metrics=current_metrics,
        baseline_metrics=baseline,
        rules=rules,
    )

    con.execute("DELETE FROM run_health WHERE as_of_date = ?", [as_of])
    if not health_df.empty:
        con.register("_tmp_health", health_df)
        con.execute("INSERT INTO run_health SELECT * FROM _tmp_health")
        con.unregister("_tmp_health")

    return health_df


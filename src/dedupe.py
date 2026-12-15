"""Lead deduplication, deterministic survivor merge, and child re-pointing (Step 4).

Clusters clean leads deterministically by:
  1. Normalised email
  2. Normalised E.164 phone (non-null)
Selects the cluster survivor by:
  1. Highest field completeness
  2. Most recent created_date
  3. Lowest lead_id lexicographically (final deterministic tie-break)
Backfills blank fields, flags conflicting merges (DUPLICATE_MERGED_CONFLICT),
builds lead_id_map, deduplicates exact/PK-duplicate child rows, re-points all
child records to survivor_lead_id, and quarantines orphans as ORPHAN_<TYPE>.
"""

from __future__ import annotations

import json
import math
from datetime import date
from typing import Any

import pandas as pd

from src.logging_utils import RunTracker

STATUS_RANK = {
    "Converted": 6,
    "Qualified": 5,
    "Working": 4,
    "New": 3,
    "Lost": 2,
    "Disqualified": 1,
    "Unknown": 0,
}

ORPHAN_REASON_CODES = {
    "activities": "ORPHAN_ACTIVITY",
    "opportunities": "ORPHAN_OPPORTUNITY",
    "orders": "ORPHAN_ORDER",
    "tickets": "ORPHAN_TICKET",
}

CHILD_PK_COLS = {
    "activities": "activity_id",
    "opportunities": "opp_id",
    "orders": "order_id",
    "tickets": "ticket_id",
}

CHILD_DATE_COLS = {
    "activities": "activity_date",
    "opportunities": "close_date",
    "orders": "order_date",
    "tickets": "opened_date",
}


def _is_missing(val: Any) -> bool:
    """Return True for None or pandas NaN/NaT values."""
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    return bool(pd.isna(val))


def _sanitize_record(rec: dict[str, Any]) -> dict[str, Any]:
    """Convert pandas NaN values back to Python None and company_size to int."""
    out: dict[str, Any] = {}
    for k, v in rec.items():
        if _is_missing(v):
            out[k] = None
        elif k == "company_size":
            out[k] = int(v)
        else:
            out[k] = v
    return out


def _completeness_score(row: dict[str, Any]) -> int:
    """Count populated core profile attributes for survivor ranking."""
    score = 0
    for col in ("phone", "company", "company_size", "industry", "country"):
        if not _is_missing(row.get(col)):
            score += 1
    if row.get("owner") not in (None, "Unassigned"):
        score += 1
    return score


def _merge_flag_lists(flag_json_list: list[str], extra_flags: list[str] | None = None) -> str:
    """Merge JSON-encoded dq_flags arrays deterministically."""
    merged: list[str] = []
    for raw_json in flag_json_list:
        for flag in json.loads(raw_json):
            if flag not in merged:
                merged.append(flag)
    for flag in extra_flags or []:
        if flag not in merged:
            merged.append(flag)
    return json.dumps(merged)


def dedupe_leads(
    clean_leads_df: pd.DataFrame,
    as_of: date,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Cluster and merge duplicate leads deterministically.

    Returns (deduped_leads_df, lead_id_map_df).
    """
    lead_cols = [
        "lead_id", "first_name", "last_name", "email", "phone", "company",
        "company_size", "industry", "country", "source", "lead_status",
        "created_date", "first_seen_date", "owner", "dq_flags",
        "trust_score", "trust_breakdown",
    ]
    map_cols = [
        "raw_lead_id", "survivor_lead_id", "match_key",
        "is_survivor", "has_conflict", "as_of_date",
    ]
    if clean_leads_df.empty:
        return pd.DataFrame(columns=lead_cols), pd.DataFrame(columns=map_cols)

    # Sort deterministically so clustering never depends on input or hash order
    ordered_df = clean_leads_df.sort_values("lead_id", kind="mergesort").reset_index(drop=True)
    records = [_sanitize_record(r) for r in ordered_df.to_dict(orient="records")]
    n = len(records)

    parent = list(range(n))
    match_reason = ["self"] * n

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int, reason: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            # Always keep lower index as representative for determinism
            low, high = (ra, rb) if ra < rb else (rb, ra)
            parent[high] = low
            if match_reason[b] == "self":
                match_reason[b] = reason

    # Pass 1: Email key (sorted by email then lead_id)
    email_first: dict[str, int] = {}
    for idx in sorted(range(n), key=lambda i: (records[i]["email"], records[i]["lead_id"])):
        em = records[idx]["email"]
        if em in email_first:
            union(email_first[em], idx, "email")
        else:
            email_first[em] = idx

    # Pass 2: Non-null normalised E.164 phone key
    phone_first: dict[str, int] = {}
    for idx in sorted(range(n), key=lambda i: (records[i]["phone"] or "", records[i]["lead_id"])):
        ph = records[idx]["phone"]
        if ph is not None:
            if ph in phone_first:
                union(phone_first[ph], idx, "phone")
            else:
                phone_first[ph] = idx

    clusters: dict[int, list[int]] = {}
    for idx in range(n):
        root_idx = find(idx)
        clusters.setdefault(root_idx, []).append(idx)

    deduped_rows: list[dict[str, Any]] = []
    map_rows: list[dict[str, Any]] = []

    for root_idx in sorted(clusters.keys(), key=lambda r: records[r]["lead_id"]):
        members = [records[i] for i in clusters[root_idx]]
        # Survivor ranking: completeness DESC, created_date DESC, lead_id ASC
        members_ranked = sorted(
            members,
            key=lambda r: (-_completeness_score(r), -r["created_date"].toordinal(), r["lead_id"]),
        )
        survivor = dict(members_ranked[0])
        survivor_id = survivor["lead_id"]
        first_seen = min(m["created_date"] for m in members_ranked)

        has_conflict = False
        extra_flags: list[str] = []

        if len(members_ranked) > 1:
            # Backfill blank attributes from non-survivors
            for alt in members_ranked[1:]:
                for col in ("first_name", "last_name", "phone", "company", "company_size", "industry", "country"):
                    if survivor.get(col) is None and alt.get(col) is not None:
                        survivor[col] = alt[col]
                if survivor.get("owner") == "Unassigned" and alt.get("owner") != "Unassigned":
                    survivor["owner"] = alt["owner"]
                if survivor.get("source") == "Unknown" and alt.get("source") != "Unknown":
                    survivor["source"] = alt["source"]

            # Detect conflicts among populated values
            distinct_statuses = {m["lead_status"] for m in members_ranked if m["lead_status"] != "Unknown"}
            if len(distinct_statuses) > 1:
                has_conflict = True
                survivor["lead_status"] = max(distinct_statuses, key=lambda s: STATUS_RANK.get(s, 0))

            distinct_owners = {m["owner"] for m in members_ranked if m["owner"] != "Unassigned"}
            if len(distinct_owners) > 1:
                has_conflict = True

            distinct_phones = {m["phone"] for m in members_ranked if m["phone"] is not None}
            if len(distinct_phones) > 1:
                has_conflict = True

            distinct_companies = {m["company"].lower() for m in members_ranked if m.get("company")}
            if len(distinct_companies) > 1:
                has_conflict = True

            distinct_names = {
                f"{(m.get('first_name') or '').lower()} {(m.get('last_name') or '').lower()}".strip()
                for m in members_ranked
            }
            if len(distinct_names) > 1:
                has_conflict = True

            if has_conflict:
                extra_flags.append("DUPLICATE_MERGED_CONFLICT")

        deduped_rows.append(
            {
                "lead_id": survivor_id,
                "first_name": survivor["first_name"],
                "last_name": survivor["last_name"],
                "email": survivor["email"],
                "phone": survivor["phone"],
                "company": survivor["company"],
                "company_size": survivor["company_size"],
                "industry": survivor["industry"],
                "country": survivor["country"],
                "source": survivor["source"],
                "lead_status": survivor["lead_status"],
                "created_date": survivor["created_date"],
                "first_seen_date": first_seen,
                "owner": survivor["owner"],
                "dq_flags": _merge_flag_lists([m["dq_flags"] for m in members_ranked], extra_flags),
                "trust_score": 100,        # Placeholder hook; scored in Phase 4
                "trust_breakdown": "[]",   # Placeholder hook; scored in Phase 4
            }
        )

        for idx in clusters[root_idx]:
            rec = records[idx]
            is_surv = rec["lead_id"] == survivor_id
            mkey = "self" if is_surv else (match_reason[idx] if match_reason[idx] != "self" else "email")
            map_rows.append(
                {
                    "raw_lead_id": rec["lead_id"],
                    "survivor_lead_id": survivor_id,
                    "match_key": mkey,
                    "is_survivor": is_surv,
                    "has_conflict": has_conflict,
                    "as_of_date": as_of,
                }
            )

    deduped_df = pd.DataFrame(deduped_rows, columns=lead_cols).sort_values("lead_id").reset_index(drop=True)
    deduped_df["company_size"] = deduped_df["company_size"].astype("Int64")
    map_df = pd.DataFrame(map_rows, columns=map_cols).sort_values("raw_lead_id").reset_index(drop=True)
    return deduped_df, map_df


def _child_reject(
    row: dict[str, Any],
    pk_col: str,
    reason_code: str,
    reason_text: str,
    as_of: date,
) -> dict[str, Any]:
    """Create a rejects row from a clean-stage child dict."""
    raw_dict = {
        k: (v.isoformat() if isinstance(v, date) else v)
        for k, v in row.items()
        if k not in {"source_file", "source_row_id", "dq_flags"}
    }
    return {
        "source_file": row["source_file"],
        "source_row_id": row["source_row_id"],
        "pk_id": row[pk_col],
        "reason_code": reason_code,
        "reason_text": reason_text,
        "raw_record": json.dumps(raw_dict, ensure_ascii=False),
        "as_of_date": as_of,
    }


def repoint_and_dedupe_child(
    table_name: str,
    df: pd.DataFrame,
    id_lookup: dict[str, str],
    as_of: date,
    first_seen_lookup: dict[str, date] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Deduplicate PKs/exact duplicates, re-point lead_id, and quarantine orphans.

    When first_seen_lookup is provided, re-evaluates EVENT_BEFORE_LEAD_CREATED
    against the merged cluster's earliest first_seen_date rather than the
    pre-merge raw lead's created_date.
    """
    pk_col = CHILD_PK_COLS[table_name]
    date_col = CHILD_DATE_COLS[table_name]
    orphan_code = ORPHAN_REASON_CODES[table_name]
    dup_code = "DUPLICATE_ACTIVITY" if table_name == "activities" else "DUPLICATE_PRIMARY_KEY"

    out_cols = [c for c in df.columns if c not in {"source_file", "source_row_id"}]
    if "raw_lead_id" not in out_cols:
        idx_lead = out_cols.index("lead_id") + 1
        out_cols.insert(idx_lead, "raw_lead_id")

    if df.empty:
        return pd.DataFrame(columns=out_cols), pd.DataFrame()

    # Sort deterministically by PK then line number
    df_sorted = df.sort_values([pk_col, "source_row_id"], kind="mergesort").reset_index(drop=True)
    seen_pks: dict[str, dict[str, Any]] = {}
    clean_rows: list[dict[str, Any]] = []
    reject_rows: list[dict[str, Any]] = []

    for rec in df_sorted.to_dict(orient="records"):
        pk = rec[pk_col]
        if pk in seen_pks:
            prev = seen_pks[pk]
            # Check if exact duplicate (ignoring source metadata) or conflicting PK
            ignore = {"source_file", "source_row_id", "dq_flags"}
            same_vals = all(rec[k] == prev[k] for k in rec if k not in ignore)
            code = dup_code if same_vals else "DUPLICATE_PRIMARY_KEY"
            msg = f"Duplicate {pk_col}={pk}" if same_vals else f"Conflicting duplicate {pk_col}={pk}"
            reject_rows.append(_child_reject(rec, pk_col, code, msg, as_of))
            continue
        seen_pks[pk] = rec

        raw_lid = rec["lead_id"]
        if raw_lid not in id_lookup:
            reject_rows.append(
                _child_reject(
                    rec,
                    pk_col,
                    orphan_code,
                    f"{pk_col}={pk} references missing or quarantined lead_id={raw_lid}",
                    as_of,
                )
            )
            continue

        out_rec = {k: v for k, v in rec.items() if k not in {"source_file", "source_row_id"}}
        out_rec["raw_lead_id"] = raw_lid
        survivor_id = id_lookup[raw_lid]
        out_rec["lead_id"] = survivor_id
        if first_seen_lookup is not None and survivor_id in first_seen_lookup:
            flags = [f for f in json.loads(out_rec["dq_flags"]) if f != "EVENT_BEFORE_LEAD_CREATED"]
            if out_rec[date_col] < first_seen_lookup[survivor_id]:
                flags.append("EVENT_BEFORE_LEAD_CREATED")
            out_rec["dq_flags"] = json.dumps(flags)
        clean_rows.append(out_rec)

    clean_df = pd.DataFrame(clean_rows, columns=out_cols)
    if not clean_df.empty:
        clean_df = clean_df.sort_values([pk_col], kind="mergesort").reset_index(drop=True)
    reject_df = pd.DataFrame(reject_rows)

    assert len(df) == len(clean_df) + len(reject_df), f"Child reconciliation failed for {table_name}"
    return clean_df, reject_df


def dedupe_and_repoint_all(
    cleaned_frames: dict[str, pd.DataFrame],
    as_of: date,
    tracker: RunTracker | None = None,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, pd.DataFrame]:
    """Run lead dedupe and child re-pointing across all 5 tables.

    Returns (final_clean_frames, lead_id_map_df, child_rejects_df).
    """
    deduped_leads, lead_id_map = dedupe_leads(cleaned_frames["leads"], as_of)
    if tracker:
        merged_count = len(cleaned_frames["leads"]) - len(deduped_leads)
        tracker.log_stage(
            "dedupe_leads",
            rows_in=len(cleaned_frames["leads"]),
            rows_out=len(deduped_leads),
            rows_rejected=merged_count,
        )

    id_lookup = dict(zip(lead_id_map["raw_lead_id"], lead_id_map["survivor_lead_id"]))
    first_seen_lookup = dict(zip(deduped_leads["lead_id"], deduped_leads["first_seen_date"]))
    final_frames: dict[str, pd.DataFrame] = {"leads": deduped_leads}
    child_rejects: list[pd.DataFrame] = []

    for child_name in ("activities", "opportunities", "orders", "tickets"):
        in_df = cleaned_frames[child_name]
        c_df, r_df = repoint_and_dedupe_child(child_name, in_df, id_lookup, as_of, first_seen_lookup)
        final_frames[child_name] = c_df
        if not r_df.empty:
            child_rejects.append(r_df)
        if tracker:
            tracker.log_stage(f"repoint_{child_name}", len(in_df), len(c_df), len(r_df))

    reject_cols = ["source_file", "source_row_id", "pk_id", "reason_code", "reason_text", "raw_record", "as_of_date"]
    rejects_df = pd.concat(child_rejects, ignore_index=True) if child_rejects else pd.DataFrame(columns=reject_cols)
    return final_frames, lead_id_map, rejects_df

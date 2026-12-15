"""Field-level data cleaning and quarantine functions (Step 3).

Each rule from docs/data_quality_rules.md is implemented as a small pure
function returning (clean_value, flags) or a reject (reason_code, reason_text).
Nothing is dropped silently: every input row ends up in either clean_df or
rejects_df, asserted at the end of clean_all().
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any

import pandas as pd

from src.logging_utils import RunTracker

HIDDEN_NULL_TOKENS = {"", "n/a", "na", "null", "none", "-", "?", "unknown"}
EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$")
MIN_VALID_DATE = date(2015, 1, 1)


def clean_text(raw: str) -> tuple[str | None, list[str]]:
    """Trim whitespace (DQ_01) and convert hidden null tokens to None (DQ_02)."""
    flags: list[str] = []
    if raw != raw.strip():
        flags.append("TRIM_WHITESPACE")
    stripped = raw.strip()
    if stripped.lower() in HIDDEN_NULL_TOKENS:
        if stripped != "":
            flags.append("HIDDEN_NULL_TO_NULL")
        return None, flags
    return stripped, flags


def clean_email(raw: str) -> tuple[str | None, list[str], tuple[str, str] | None]:
    """Validate and normalise email (DQ_03, DQ_04, DQ_05).

    Preserves synthetic .example.com domains while quarantining missing or
    syntactically broken addresses.
    """
    val, flags = clean_text(raw)
    if val is None:
        return None, flags, ("MISSING_EMAIL_ANON", "Email is missing or hidden null")

    if " " in val:
        return None, flags, ("INVALID_EMAIL", f"Email contains internal whitespace: {val!r}")

    lowered = val.lower()
    if lowered != val:
        flags.append("UNNORMALISED_EMAIL")

    if not EMAIL_RE.match(lowered):
        return None, flags, ("INVALID_EMAIL", f"Email fails syntax validation: {val!r}")

    return lowered, flags, None


def clean_phone(raw: str, canonical_country: str | None) -> tuple[str | None, list[str]]:
    """Normalise phone to E.164 with India (+91) default (DQ_06, DQ_07, DQ_08)."""
    val, flags = clean_text(raw)
    if val is None:
        flags.append("MISSING_PHONE")
        return None, flags

    digits = re.sub(r"\D", "", val)
    if len(digits) < 10 or len(set(digits)) == 1 or digits in {"1234567890", "0123456789"}:
        flags.append("INVALID_PHONE_PLACEHOLDER")
        return None, flags

    has_us_parens = "(" in val and ")" in val
    if val.startswith("+") and 11 <= len(digits) <= 15:
        e164 = f"+{digits}"
    elif len(digits) == 12 and digits.startswith("91"):
        e164 = f"+{digits}"
    elif len(digits) == 11 and digits.startswith("0"):
        e164 = f"+91{digits[1:]}"
    elif len(digits) == 10:
        if has_us_parens or canonical_country == "USA":
            e164 = f"+1{digits}"
        else:
            e164 = f"+91{digits}"
    elif 11 <= len(digits) <= 15:
        e164 = f"+{digits}"
    else:
        flags.append("INVALID_PHONE_PLACEHOLDER")
        return None, flags

    if e164 != val:
        flags.append("UNNORMALISED_PHONE")
    return e164, flags


def parse_date(
    raw: str,
    as_of: date,
    *,
    allow_future: bool = False,
    future_reason_code: str = "FUTURE_EVENT_DATE",
) -> tuple[date | None, list[str], tuple[str, str] | None]:
    """Parse YYYY-MM-DD, DD/MM/YYYY, or DD-Mon-YYYY with ambiguity & future checks.

    Ambiguous NN/NN/YYYY (both parts <= 12) defaults to DD/MM/YYYY per
    DATA_DICTIONARY.md and adds AMBIGUOUS_DATE to flags.
    """
    val, flags = clean_text(raw)
    if val is None:
        return None, flags, ("INVALID_DATE", "Date value is missing")

    parsed: date | None = None
    if re.match(r"^\d{4}-\d{2}-\d{2}$", val):
        try:
            parsed = datetime.strptime(val, "%Y-%m-%d").date()
        except ValueError:
            parsed = None
    elif re.match(r"^\d{2}-[A-Za-z]{3}-\d{4}$", val):
        try:
            parsed = datetime.strptime(val, "%d-%b-%Y").date()
            flags.append("MIXED_DATE_FORMAT")
        except ValueError:
            parsed = None
    else:
        m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", val)
        if m:
            p1, p2, yyyy = int(m.group(1)), int(m.group(2)), int(m.group(3))
            flags.append("MIXED_DATE_FORMAT")
            if p1 > 12:
                try:
                    parsed = date(yyyy, p2, p1)
                except ValueError:
                    parsed = None
            elif p2 > 12:
                try:
                    parsed = date(yyyy, p1, p2)
                except ValueError:
                    parsed = None
            else:
                try:
                    parsed = date(yyyy, p2, p1)
                    flags.append("AMBIGUOUS_DATE")
                except ValueError:
                    parsed = None

    if parsed is None or parsed < MIN_VALID_DATE:
        return None, flags, ("INVALID_DATE", f"Unparseable or out-of-range date: {raw!r}")

    if not allow_future and parsed > as_of:
        return None, flags, (
            future_reason_code,
            f"Date {parsed.isoformat()} exceeds as_of_date {as_of.isoformat()}",
        )

    return parsed, flags, None


def clean_amount(
    raw: str,
    *,
    require_positive: bool = True,
) -> tuple[float | None, list[str], tuple[str, str] | None]:
    """Strip currency symbols/commas and validate numeric amount (DQ_16, DQ_17)."""
    val, flags = clean_text(raw)
    if val is None:
        return None, flags, ("INVALID_AMOUNT", "Amount is missing")

    if "$" in val or "," in val:
        flags.append("FORMATTED_AMOUNT")

    cleaned = re.sub(r"[$€£₹,\s]", "", val)
    cleaned = re.sub(r"^(USD|INR|EUR|GBP)", "", cleaned, flags=re.IGNORECASE).strip()
    try:
        num = float(cleaned)
    except ValueError:
        return None, flags, ("INVALID_AMOUNT", f"Non-numeric amount: {raw!r}")

    if num < 0 or (require_positive and num <= 0):
        return None, flags, ("INVALID_AMOUNT", f"Amount must be > 0, got {num}")

    return round(num, 2), flags, None


def clean_company_size(raw: str) -> tuple[int | None, list[str]]:
    """Parse integer employee count; return None with flag when missing/invalid."""
    val, flags = clean_text(raw)
    if val is None:
        flags.append("MISSING_COMPANY_SIZE")
        return None, flags
    cleaned = val.replace(",", "")
    try:
        size = int(float(cleaned))
        if size <= 0:
            flags.append("MISSING_COMPANY_SIZE")
            return None, flags
        return size, flags
    except ValueError:
        flags.append("MISSING_COMPANY_SIZE")
        return None, flags


def clean_canonical_value(
    raw: str,
    canonical_map: dict[str, str],
    *,
    unnormalised_flag: str | None = None,
    missing_flag: str | None = None,
    default_value: str | None = None,
    unknown_flag: str | None = None,
    reject_on_unknown: str | None = None,
) -> tuple[str | None, list[str], tuple[str, str] | None]:
    """Normalise a categorical field using canonical_maps from config/rules.yaml."""
    val, flags = clean_text(raw)
    if val is None:
        if missing_flag:
            flags.append(missing_flag)
        if reject_on_unknown and default_value is None:
            return None, flags, (reject_on_unknown, "Required categorical value is missing")
        return default_value, flags, None

    mapped = canonical_map.get(val.lower())
    if mapped is not None:
        if mapped != val and unnormalised_flag:
            flags.append(unnormalised_flag)
        return mapped, flags, None

    if reject_on_unknown:
        return None, flags, (reject_on_unknown, f"Value {val!r} not in canonical dictionary")

    if unknown_flag:
        flags.append(unknown_flag)
    return val if default_value is None else default_value, flags, None


def _make_reject(
    row: pd.Series,
    pk_col: str,
    reason_code: str,
    reason_text: str,
    as_of: date,
) -> dict[str, Any]:
    """Build a standard rejects record preserving original raw row JSON."""
    raw_dict = {k: v for k, v in row.items() if k not in {"source_file", "source_row_id"}}
    return {
        "source_file": row["source_file"],
        "source_row_id": row["source_row_id"],
        "pk_id": row.get(pk_col, ""),
        "reason_code": reason_code,
        "reason_text": reason_text,
        "raw_record": json.dumps(raw_dict, ensure_ascii=False),
        "as_of_date": as_of,
    }


def _dedupe_flags(flags: list[str]) -> str:
    """Return deterministic JSON list of unique flag codes."""
    seen: list[str] = []
    for f in flags:
        if f not in seen:
            seen.append(f)
    return json.dumps(seen)


def clean_leads(df: pd.DataFrame, rules: dict[str, Any], as_of: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean leads.csv row by row; return (clean_df, rejects_df)."""
    cmaps = rules["canonical_maps"]
    clean_rows: list[dict[str, Any]] = []
    reject_rows: list[dict[str, Any]] = []

    for _, row in df.iterrows():
        flags: list[str] = []

        lead_id, f_id = clean_text(row["lead_id"])
        flags.extend(f_id)
        if not lead_id:
            reject_rows.append(_make_reject(row, "lead_id", "MISSING_PRIMARY_KEY", "Missing lead_id", as_of))
            continue

        email, f_em, em_err = clean_email(row["email"])
        flags.extend(f_em)
        if em_err:
            reject_rows.append(_make_reject(row, "lead_id", em_err[0], em_err[1], as_of))
            continue

        created_dt, f_dt, dt_err = parse_date(row["created_date"], as_of, allow_future=False)
        flags.extend(f_dt)
        if dt_err:
            reject_rows.append(_make_reject(row, "lead_id", dt_err[0], dt_err[1], as_of))
            continue

        first_name, f_fn = clean_text(row["first_name"])
        last_name, f_ln = clean_text(row["last_name"])
        company, f_co = clean_text(row["company"])
        industry, f_ind = clean_text(row["industry"])
        flags.extend(f_fn + f_ln + f_co + f_ind)

        country, f_ctry, _ = clean_canonical_value(
            row["country"],
            cmaps["country"],
            unnormalised_flag="UNNORMALISED_COUNTRY",
            missing_flag="MISSING_COUNTRY",
            default_value=None,
            unknown_flag="UNKNOWN_COUNTRY",
        )
        flags.extend(f_ctry)

        phone, f_ph = clean_phone(row["phone"], country)
        flags.extend(f_ph)

        company_size, f_cs = clean_company_size(row["company_size"])
        flags.extend(f_cs)

        source_map = cmaps.get("source", {})
        source_val, f_src = clean_text(row["source"])
        flags.extend(f_src)
        if source_val is None:
            flags.append("UNKNOWN_SOURCE")
            source_val = "Unknown"
        elif source_map and source_val.lower() in source_map:
            mapped_src = source_map[source_val.lower()]
            if mapped_src != source_val:
                flags.append("UNNORMALISED_SOURCE")
            source_val = mapped_src

        lead_status, f_st, _ = clean_canonical_value(
            row["lead_status"],
            cmaps["lead_status"],
            unnormalised_flag="UNNORMALISED_STATUS",
            missing_flag="UNKNOWN_LEAD_STATUS",
            default_value="Unknown",
            unknown_flag="UNKNOWN_LEAD_STATUS",
        )
        flags.extend(f_st)

        owner, f_own = clean_text(row["owner"])
        flags.extend(f_own)
        if owner is None:
            flags.append("UNASSIGNED_OWNER")
            owner = "Unassigned"

        clean_rows.append(
            {
                "lead_id": lead_id,
                "first_name": first_name,
                "last_name": last_name,
                "email": email,
                "phone": phone,
                "company": company,
                "company_size": company_size,
                "industry": industry,
                "country": country,
                "source": source_val,
                "lead_status": lead_status,
                "created_date": created_dt,
                "owner": owner,
                "dq_flags": _dedupe_flags(flags),
                "source_file": row["source_file"],
                "source_row_id": row["source_row_id"],
            }
        )

    clean_cols = [
        "lead_id", "first_name", "last_name", "email", "phone", "company",
        "company_size", "industry", "country", "source", "lead_status",
        "created_date", "owner", "dq_flags", "source_file", "source_row_id",
    ]
    return pd.DataFrame(clean_rows, columns=clean_cols), pd.DataFrame(reject_rows)


def clean_activities(
    df: pd.DataFrame,
    rules: dict[str, Any],
    as_of: date,
    lead_created_dates: dict[str, date],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean activities.csv row by row; quarantine invalid dates/types."""
    cmap = rules["canonical_maps"]["activity_type"]
    clean_rows: list[dict[str, Any]] = []
    reject_rows: list[dict[str, Any]] = []

    for _, row in df.iterrows():
        flags: list[str] = []
        act_id, f1 = clean_text(row["activity_id"])
        lead_id, f2 = clean_text(row["lead_id"])
        flags.extend(f1 + f2)
        if not act_id or not lead_id:
            reject_rows.append(_make_reject(row, "activity_id", "MISSING_PRIMARY_KEY", "Missing activity_id or lead_id", as_of))
            continue

        act_type, f_at, at_err = clean_canonical_value(
            row["activity_type"],
            cmap,
            unnormalised_flag="UNNORMALISED_CATEGORY",
            reject_on_unknown="INVALID_CATEGORY",
        )
        flags.extend(f_at)
        if at_err:
            reject_rows.append(_make_reject(row, "activity_id", at_err[0], at_err[1], as_of))
            continue

        act_dt, f_dt, dt_err = parse_date(
            row["activity_date"], as_of, allow_future=False, future_reason_code="FUTURE_ACTIVITY_DATE"
        )
        flags.extend(f_dt)
        if dt_err:
            reject_rows.append(_make_reject(row, "activity_id", dt_err[0], dt_err[1], as_of))
            continue

        if lead_id in lead_created_dates and act_dt < lead_created_dates[lead_id]:
            flags.append("EVENT_BEFORE_LEAD_CREATED")

        clean_rows.append(
            {
                "activity_id": act_id,
                "lead_id": lead_id,
                "activity_type": act_type,
                "activity_date": act_dt,
                "dq_flags": _dedupe_flags(flags),
                "source_file": row["source_file"],
                "source_row_id": row["source_row_id"],
            }
        )

    cols = ["activity_id", "lead_id", "activity_type", "activity_date", "dq_flags", "source_file", "source_row_id"]
    return pd.DataFrame(clean_rows, columns=cols), pd.DataFrame(reject_rows)


def clean_opportunities(
    df: pd.DataFrame,
    rules: dict[str, Any],
    as_of: date,
    lead_created_dates: dict[str, date],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean opportunities.csv row by row."""
    cmap = rules["canonical_maps"]["opp_stage"]
    closed_stages = {rules["closed_won_stage"], rules["closed_lost_stage"]}
    clean_rows: list[dict[str, Any]] = []
    reject_rows: list[dict[str, Any]] = []

    for _, row in df.iterrows():
        flags: list[str] = []
        opp_id, f1 = clean_text(row["opp_id"])
        lead_id, f2 = clean_text(row["lead_id"])
        flags.extend(f1 + f2)
        if not opp_id or not lead_id:
            reject_rows.append(_make_reject(row, "opp_id", "MISSING_PRIMARY_KEY", "Missing opp_id or lead_id", as_of))
            continue

        stage, f_st, st_err = clean_canonical_value(
            row["stage"], cmap, unnormalised_flag="UNNORMALISED_CATEGORY", reject_on_unknown="INVALID_CATEGORY"
        )
        flags.extend(f_st)
        if st_err:
            reject_rows.append(_make_reject(row, "opp_id", st_err[0], st_err[1], as_of))
            continue

        amount_usd, f_amt, amt_err = clean_amount(row["amount"], require_positive=True)
        flags.extend(f_amt)
        if amt_err:
            reject_rows.append(_make_reject(row, "opp_id", amt_err[0], amt_err[1], as_of))
            continue

        # Open opps legitimately have expected close_date > as_of_date
        close_dt, f_dt, dt_err = parse_date(row["close_date"], as_of, allow_future=True)
        flags.extend(f_dt)
        if dt_err:
            reject_rows.append(_make_reject(row, "opp_id", dt_err[0], dt_err[1], as_of))
            continue

        if stage in closed_stages and close_dt > as_of:
            flags.append("CLOSED_OPP_FUTURE_DATE")
        if lead_id in lead_created_dates and close_dt < lead_created_dates[lead_id]:
            flags.append("EVENT_BEFORE_LEAD_CREATED")

        clean_rows.append(
            {
                "opp_id": opp_id,
                "lead_id": lead_id,
                "stage": stage,
                "amount_usd": amount_usd,
                "close_date": close_dt,
                "dq_flags": _dedupe_flags(flags),
                "source_file": row["source_file"],
                "source_row_id": row["source_row_id"],
            }
        )

    cols = ["opp_id", "lead_id", "stage", "amount_usd", "close_date", "dq_flags", "source_file", "source_row_id"]
    return pd.DataFrame(clean_rows, columns=cols), pd.DataFrame(reject_rows)


def clean_orders(
    df: pd.DataFrame,
    as_of: date,
    lead_created_dates: dict[str, date],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean orders.csv row by row."""
    clean_rows: list[dict[str, Any]] = []
    reject_rows: list[dict[str, Any]] = []

    for _, row in df.iterrows():
        flags: list[str] = []
        order_id, f1 = clean_text(row["order_id"])
        lead_id, f2 = clean_text(row["lead_id"])
        flags.extend(f1 + f2)
        if not order_id or not lead_id:
            reject_rows.append(_make_reject(row, "order_id", "MISSING_PRIMARY_KEY", "Missing order_id or lead_id", as_of))
            continue

        order_dt, f_od, od_err = parse_date(row["order_date"], as_of, allow_future=False)
        flags.extend(f_od)
        if od_err:
            reject_rows.append(_make_reject(row, "order_id", od_err[0], od_err[1], as_of))
            continue

        end_dt, f_ed, ed_err = parse_date(row["contract_end_date"], as_of, allow_future=True)
        flags.extend(f_ed)
        if ed_err:
            reject_rows.append(_make_reject(row, "order_id", ed_err[0], ed_err[1], as_of))
            continue

        if end_dt < order_dt:
            reject_rows.append(
                _make_reject(
                    row,
                    "order_id",
                    "INVALID_CONTRACT_DATES",
                    f"contract_end_date {end_dt} < order_date {order_dt}",
                    as_of,
                )
            )
            continue

        amount_usd, f_amt, amt_err = clean_amount(row["amount"], require_positive=True)
        flags.extend(f_amt)
        if amt_err:
            reject_rows.append(_make_reject(row, "order_id", amt_err[0], amt_err[1], as_of))
            continue

        if lead_id in lead_created_dates and order_dt < lead_created_dates[lead_id]:
            flags.append("EVENT_BEFORE_LEAD_CREATED")

        clean_rows.append(
            {
                "order_id": order_id,
                "lead_id": lead_id,
                "order_date": order_dt,
                "amount_usd": amount_usd,
                "contract_end_date": end_dt,
                "dq_flags": _dedupe_flags(flags),
                "source_file": row["source_file"],
                "source_row_id": row["source_row_id"],
            }
        )

    cols = ["order_id", "lead_id", "order_date", "amount_usd", "contract_end_date", "dq_flags", "source_file", "source_row_id"]
    return pd.DataFrame(clean_rows, columns=cols), pd.DataFrame(reject_rows)


def clean_tickets(
    df: pd.DataFrame,
    rules: dict[str, Any],
    as_of: date,
    lead_created_dates: dict[str, date],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Clean tickets.csv row by row."""
    st_map = rules["canonical_maps"]["ticket_status"]
    sev_map = rules["canonical_maps"]["ticket_severity"]
    clean_rows: list[dict[str, Any]] = []
    reject_rows: list[dict[str, Any]] = []

    for _, row in df.iterrows():
        flags: list[str] = []
        ticket_id, f1 = clean_text(row["ticket_id"])
        lead_id, f2 = clean_text(row["lead_id"])
        flags.extend(f1 + f2)
        if not ticket_id or not lead_id:
            reject_rows.append(_make_reject(row, "ticket_id", "MISSING_PRIMARY_KEY", "Missing ticket_id or lead_id", as_of))
            continue

        opened_dt, f_dt, dt_err = parse_date(row["opened_date"], as_of, allow_future=False)
        flags.extend(f_dt)
        if dt_err:
            reject_rows.append(_make_reject(row, "ticket_id", dt_err[0], dt_err[1], as_of))
            continue

        status, f_st, st_err = clean_canonical_value(
            row["status"], st_map, unnormalised_flag="UNNORMALISED_CATEGORY", reject_on_unknown="INVALID_CATEGORY"
        )
        flags.extend(f_st)
        if st_err:
            reject_rows.append(_make_reject(row, "ticket_id", st_err[0], st_err[1], as_of))
            continue

        severity, f_sev, sev_err = clean_canonical_value(
            row["severity"], sev_map, unnormalised_flag="UNNORMALISED_CATEGORY", reject_on_unknown="INVALID_CATEGORY"
        )
        flags.extend(f_sev)
        if sev_err:
            reject_rows.append(_make_reject(row, "ticket_id", sev_err[0], sev_err[1], as_of))
            continue

        if lead_id in lead_created_dates and opened_dt < lead_created_dates[lead_id]:
            flags.append("EVENT_BEFORE_LEAD_CREATED")

        clean_rows.append(
            {
                "ticket_id": ticket_id,
                "lead_id": lead_id,
                "opened_date": opened_dt,
                "status": status,
                "severity": severity,
                "dq_flags": _dedupe_flags(flags),
                "source_file": row["source_file"],
                "source_row_id": row["source_row_id"],
            }
        )

    cols = ["ticket_id", "lead_id", "opened_date", "status", "severity", "dq_flags", "source_file", "source_row_id"]
    return pd.DataFrame(clean_rows, columns=cols), pd.DataFrame(reject_rows)


def clean_all(
    raw_frames: dict[str, pd.DataFrame],
    rules: dict[str, Any],
    as_of: date,
    tracker: RunTracker | None = None,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Clean all 5 tables and assert rows_in == rows_clean + rows_rejected for each."""
    cleaned: dict[str, pd.DataFrame] = {}
    all_rejects: list[pd.DataFrame] = []

    c_leads, r_leads = clean_leads(raw_frames["leads"], rules, as_of)
    assert len(raw_frames["leads"]) == len(c_leads) + len(r_leads), "Row reconciliation failed for leads"
    cleaned["leads"] = c_leads
    all_rejects.append(r_leads)
    if tracker:
        tracker.log_stage("clean_leads", len(raw_frames["leads"]), len(c_leads), len(r_leads))

    lead_created_dates = dict(zip(c_leads["lead_id"], c_leads["created_date"]))

    child_calls = [
        ("activities", clean_activities(raw_frames["activities"], rules, as_of, lead_created_dates)),
        ("opportunities", clean_opportunities(raw_frames["opportunities"], rules, as_of, lead_created_dates)),
        ("orders", clean_orders(raw_frames["orders"], as_of, lead_created_dates)),
        ("tickets", clean_tickets(raw_frames["tickets"], rules, as_of, lead_created_dates)),
    ]
    for name, (c_df, r_df) in child_calls:
        raw_len = len(raw_frames[name])
        assert raw_len == len(c_df) + len(r_df), f"Row reconciliation failed for {name}"
        cleaned[name] = c_df
        all_rejects.append(r_df)
        if tracker:
            tracker.log_stage(f"clean_{name}", raw_len, len(c_df), len(r_df))

    reject_cols = ["source_file", "source_row_id", "pk_id", "reason_code", "reason_text", "raw_record", "as_of_date"]
    non_empty_rejects = [r for r in all_rejects if not r.empty]
    rejects_df = pd.concat(non_empty_rejects, ignore_index=True) if non_empty_rejects else pd.DataFrame(columns=reject_cols)
    return cleaned, rejects_df

"""Read-only data profiling script for raw CRM Lifecycle ETL extracts.

Reads all CSV files from data/raw/ with dtype=str and keep_default_na=False so
no value is silently coerced, checks every data quality and cross-file rule
relative to an explicit --as-of reference date (default: 2026-11-16), and
writes:
  - profiling/data_profile.md
  - profiling/data_profile.json
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd


RAW_FILES = [
    "leads.csv",
    "activities.csv",
    "opportunities.csv",
    "orders.csv",
    "tickets.csv",
]

HIDDEN_NULL_TOKENS = {"", "n/a", "na", "null", "none", "-", "?", "unknown"}

EXPECTED_CATEGORIES = {
    "leads.lead_status": {"New", "Working", "Qualified", "Converted", "Lost", "Disqualified"},
    "activities.activity_type": {
        "web_visit",
        "email_open",
        "form_submit",
        "call",
        "meeting",
        "demo_request",
    },
    "opportunities.stage": {
        "Qualification",
        "Proposal",
        "Negotiation",
        "Closed Won",
        "Closed Lost",
    },
    "tickets.status": {"Open", "Pending", "Escalated", "Closed"},
    "tickets.severity": {"Low", "Medium", "High"},
}

TYPO_DOMAINS = {
    "gmial.com",
    "gmai.com",
    "gamil.com",
    "yaho.com",
    "yahooo.com",
    "hotmal.com",
    "outlok.com",
    "gnail.com",
}

FAKE_DOMAIN_MARKERS = ("example.com", "test.com", "mailinator.com", "mailinator", "fake.com")
ROLE_PREFIXES = {
    "info",
    "admin",
    "administrator",
    "support",
    "sales",
    "contact",
    "hello",
    "noreply",
    "no-reply",
    "team",
    "billing",
    "office",
}

DATE_PATTERNS: list[tuple[str, str, str]] = [
    ("YYYY-MM-DD", r"^\d{4}-\d{2}-\d{2}$", "%Y-%m-%d"),
    ("DD/MM/YYYY", r"^\d{2}/\d{2}/\d{4}$", "%d/%m/%Y"),
    ("YYYY/MM/DD", r"^\d{4}/\d{2}/\d{2}$", "%Y/%m/%d"),
    ("DD-Mon-YYYY", r"^\d{2}-[A-Za-z]{3}-\d{4}$", "%d-%b-%Y"),
    ("DD-MM-YYYY", r"^\d{2}-\d{2}-\d{4}$", "%d-%m-%Y"),
    ("YYYY-MM-DDTHH:MM:SS", r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}$", "%Y-%m-%d"),
]


def pct(count: int, total: int) -> float:
    """Return percentage rounded to 2 decimals, safe for total == 0."""
    if total == 0:
        return 0.0
    return round((count / total) * 100.0, 2)


def sample_values(values: list[str], limit: int = 5) -> list[str]:
    """Return up to `limit` distinct concrete example values preserving order."""
    seen: list[str] = []
    for val in values:
        if val not in seen:
            seen.append(val)
        if len(seen) >= limit:
            break
    return seen


def is_hidden_null(value: str) -> bool:
    """Return True if value is blank or one of the hidden null placeholders."""
    return value.strip().lower() in HIDDEN_NULL_TOKENS


def inspect_file_metadata(path: Path) -> dict[str, Any]:
    """Inspect encoding, BOM, delimiter, and completely blank rows from raw bytes."""
    raw_bytes = path.read_bytes()
    has_utf8_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    has_utf16_bom = raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff"))

    try:
        text = raw_bytes.decode("utf-8-sig" if has_utf8_bom else "utf-8")
        encoding = "utf-8-sig (with BOM)" if has_utf8_bom else "utf-8 (no BOM)"
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")
        encoding = "latin-1 (non-utf8)"

    lines = text.splitlines()
    sample_chunk = "\n".join(lines[:20])
    try:
        dialect = csv.Sniffer().sniff(sample_chunk, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","

    blank_line_numbers = [idx for idx, line in enumerate(lines[1:], start=2) if line.strip() == ""]

    return {
        "file": path.name,
        "size_bytes": len(raw_bytes),
        "encoding": encoding,
        "has_utf8_bom": has_utf8_bom,
        "has_utf16_bom": has_utf16_bom,
        "delimiter": repr(delimiter),
        "raw_data_lines": max(len(lines) - 1, 0),
        "completely_blank_rows": len(blank_line_numbers),
        "blank_row_numbers_sample": blank_line_numbers[:5],
    }


def load_raw_csv(path: Path) -> pd.DataFrame:
    """Load CSV strictly as strings with no automatic NA coercion."""
    return pd.read_csv(
        path,
        dtype=str,
        keep_default_na=False,
        na_filter=False,
        encoding="utf-8-sig",
    )


def detect_date_format(value: str) -> str:
    """Classify a stripped date string into a known format label or 'unrecognised'."""
    s = value.strip()
    if is_hidden_null(s):
        return "null_or_empty"
    for label, pattern, _ in DATE_PATTERNS:
        if re.match(pattern, s):
            return label
    return "unrecognised"


def parse_date_strict(value: str) -> tuple[date | None, str, bool]:
    """Parse a date string without system clock dependency.

    Returns (parsed_date, format_label, is_ambiguous_dd_mm).
    For slash dates NN/NN/YYYY:
      - If first part > 12, it must be DD/MM/YYYY.
      - If second part > 12, it must be MM/DD/YYYY.
      - If both parts <= 12, it is ambiguous (parsed as DD/MM/YYYY by convention).
    """
    s = value.strip()
    if is_hidden_null(s):
        return None, "null_or_empty", False

    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        try:
            return datetime.strptime(s, "%Y-%m-%d").date(), "YYYY-MM-DD", False
        except ValueError:
            return None, "invalid_YYYY-MM-DD", False

    if re.match(r"^\d{2}-[A-Za-z]{3}-\d{4}$", s):
        try:
            return datetime.strptime(s, "%d-%b-%Y").date(), "DD-Mon-YYYY", False
        except ValueError:
            return None, "invalid_DD-Mon-YYYY", False

    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", s)
    if m:
        p1, p2, yyyy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if p1 > 12:
            try:
                return date(yyyy, p2, p1), "DD/MM/YYYY", False
            except ValueError:
                return None, "invalid_DD/MM/YYYY", False
        if p2 > 12:
            try:
                return date(yyyy, p1, p2), "MM/DD/YYYY", False
            except ValueError:
                return None, "invalid_MM/DD/YYYY", False
        try:
            return date(yyyy, p2, p1), "AMBIGUOUS_SLASH_DATE", True
        except ValueError:
            return None, "invalid_SLASH_DATE", False

    m_dash = re.match(r"^(\d{2})-(\d{2})-(\d{4})$", s)
    if m_dash:
        p1, p2, yyyy = int(m_dash.group(1)), int(m_dash.group(2)), int(m_dash.group(3))
        try:
            return date(yyyy, p2, p1), "DD-MM-YYYY", (p1 <= 12 and p2 <= 12)
        except ValueError:
            return None, "invalid_DD-MM-YYYY", False

    return None, "unparseable", False


def parse_amount(value: str) -> tuple[float | None, dict[str, Any]]:
    """Inspect a currency/amount string and return numeric value + formatting flags."""
    s = value.strip()
    flags = {
        "is_null": is_hidden_null(s),
        "has_currency_symbol": bool(re.search(r"[$€£₹]|USD|INR|EUR|GBP", s, re.IGNORECASE)),
        "has_comma": "," in s,
        "non_numeric": False,
        "currency_tokens": re.findall(r"[$€£₹]|USD|INR|EUR|GBP", s, flags=re.IGNORECASE),
    }
    if flags["is_null"]:
        return None, flags

    cleaned = re.sub(r"[$€£₹,\s]", "", s)
    cleaned = re.sub(r"^(USD|INR|EUR|GBP)", "", cleaned, flags=re.IGNORECASE).strip()
    try:
        return float(cleaned), flags
    except ValueError:
        flags["non_numeric"] = True
        return None, flags


def profile_columns(df: pd.DataFrame) -> dict[str, Any]:
    """Compute per-column profiling stats for a single DataFrame."""
    total_rows = len(df)
    col_stats: dict[str, Any] = {}

    for col in df.columns:
        series = df[col]
        empty_mask = series == ""
        ws_only_mask = (series != "") & (series.str.strip() == "")
        hidden_null_mask = (~empty_mask) & (~ws_only_mask) & (
            series.str.strip().str.lower().isin(HIDDEN_NULL_TOKENS - {""})
        )
        any_null_mask = series.map(is_hidden_null)
        lead_trail_ws_mask = (series != "") & (series != series.str.strip())

        non_null_vals = series[~any_null_mask]
        vc = non_null_vals.value_counts()
        top_10 = [
            {"value": val, "count": int(cnt), "pct": pct(int(cnt), total_rows)}
            for val, cnt in vc.head(10).items()
        ]

        min_val = None
        max_val = None
        if len(non_null_vals) > 0:
            if col in {"created_date", "activity_date", "close_date", "order_date", "contract_end_date", "opened_date"}:
                parsed_dates = [d for d, _, _ in (parse_date_strict(v) for v in non_null_vals) if d is not None]
                if parsed_dates:
                    min_val = min(parsed_dates).isoformat()
                    max_val = max(parsed_dates).isoformat()
            elif col in {"amount", "company_size"}:
                parsed_nums = [n for n, _ in (parse_amount(v) for v in non_null_vals) if n is not None]
                if parsed_nums:
                    min_val = min(parsed_nums)
                    max_val = max(parsed_nums)
            else:
                min_val = str(non_null_vals.min())
                max_val = str(non_null_vals.max())

        col_stats[col] = {
            "empty_count": int(empty_mask.sum()),
            "whitespace_only_count": int(ws_only_mask.sum()),
            "hidden_null_count": int(hidden_null_mask.sum()),
            "hidden_null_examples": sample_values(series[hidden_null_mask].tolist()),
            "total_null_or_hidden": int(any_null_mask.sum()),
            "total_null_pct": pct(int(any_null_mask.sum()), total_rows),
            "leading_trailing_ws_count": int(lead_trail_ws_mask.sum()),
            "leading_trailing_ws_examples": sample_values([repr(v) for v in series[lead_trail_ws_mask].tolist()]),
            "distinct_non_null": int(non_null_vals.nunique()),
            "distinct_raw": int(series.nunique()),
            "min": min_val,
            "max": max_val,
            "top_10": top_10,
        }
    return col_stats


def normalize_email(raw_email: str) -> str:
    """Normalize email for duplicate matching (strip + lowercase)."""
    s = raw_email.strip().lower()
    return "" if is_hidden_null(s) else s


def normalize_phone(raw_phone: str) -> tuple[str, str]:
    """Normalize phone into (digits_only, canonical_10_digits_or_digits)."""
    s = raw_phone.strip()
    if is_hidden_null(s):
        return "", ""
    digits = re.sub(r"\D", "", s)
    if len(digits) == 12 and digits.startswith("91"):
        return digits, digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits, digits[1:]
    if len(digits) == 11 and digits.startswith("1"):
        return digits, digits[1:]
    return digits, digits


def profile_leads(leads_df: pd.DataFrame, as_of: date) -> dict[str, Any]:
    """Run all lead-specific profiling checks."""
    total = len(leads_df)
    issues: dict[str, Any] = {}

    # 1. Email checks
    email_categories: dict[str, list[str]] = defaultdict(list)
    domain_counts: Counter[str] = Counter()
    for raw in leads_df["email"]:
        s = raw.strip()
        if is_hidden_null(s):
            email_categories["missing"].append(repr(raw))
            continue
        if " " in raw:
            email_categories["contains_spaces"].append(repr(raw))
        if any(ch.isupper() for ch in s):
            email_categories["has_uppercase"].append(raw)
        at_count = s.count("@")
        if at_count == 0:
            email_categories["no_at_symbol"].append(raw)
            continue
        if at_count > 1:
            email_categories["multiple_at_symbols"].append(raw)
            continue

        local, domain = s.lower().split("@", 1)
        domain_counts[domain] += 1
        if "+" in local:
            email_categories["plus_addressing"].append(raw)
        if local.endswith(".") or domain.endswith(".") or s.endswith("."):
            email_categories["trailing_dot"].append(raw)
        if domain in TYPO_DOMAINS:
            email_categories["typo_domain"].append(raw)
        if any(marker in domain for marker in FAKE_DOMAIN_MARKERS):
            email_categories["test_or_fake_domain"].append(raw)
        if local.split("+")[0] in ROLE_PREFIXES:
            email_categories["role_account"].append(raw)
        if not re.match(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$", s.lower()):
            email_categories["invalid_syntax"].append(raw)

    issues["email"] = {
        key: {"count": len(vals), "pct": pct(len(vals), total), "examples": sample_values(vals)}
        for key, vals in sorted(email_categories.items())
    }
    issues["email_domains_top_15"] = [
        {"domain": dom, "count": cnt, "pct": pct(cnt, total)}
        for dom, cnt in domain_counts.most_common(15)
    ]

    # 2. Phone checks
    phone_formats: Counter[str] = Counter()
    phone_issues: dict[str, list[str]] = defaultdict(list)
    for raw in leads_df["phone"]:
        s = raw.strip()
        if is_hidden_null(s):
            phone_issues["null_or_empty"].append(repr(raw))
            phone_formats["null_or_empty"] += 1
            continue

        if s.startswith("+91"):
            phone_formats["starts_with_+91"] += 1
        elif s.startswith("91-") or (s.startswith("91") and len(re.sub(r"\D", "", s)) == 12):
            phone_formats["starts_with_91_no_plus"] += 1
        elif s.startswith("0"):
            phone_formats["leading_0"] += 1
        elif "(" in s or ")" in s:
            phone_formats["has_brackets"] += 1
        elif "-" in s:
            phone_formats["has_dashes"] += 1
        elif " " in s:
            phone_formats["has_spaces"] += 1
        else:
            phone_formats["digits_or_other_plain"] += 1

        if re.search(r"[^0-9+\-\s()]", s):
            phone_issues["unexpected_non_digits"].append(raw)

        digits, canonical = normalize_phone(s)
        if len(digits) < 10:
            phone_issues["too_short_lt_10_digits"].append(raw)
        if len(canonical) > 10 and not (len(digits) == 12 and digits.startswith("91")):
            phone_issues["too_long_gt_10_local_digits"].append(raw)
        if len(digits) > 15:
            phone_issues["too_long_gt_15_total_digits"].append(raw)
        if len(digits) > 0 and len(set(digits)) == 1:
            phone_issues["all_same_digit"].append(raw)
        if digits in {"12345", "123456", "1234567890", "0123456789"}:
            phone_issues["sequential_placeholder"].append(raw)

    issues["phone_formats"] = [
        {"format": fmt, "count": cnt, "pct": pct(cnt, total)}
        for fmt, cnt in phone_formats.most_common()
    ]
    issues["phone_issues"] = {
        key: {"count": len(vals), "pct": pct(len(vals), total), "examples": sample_values(vals)}
        for key, vals in sorted(phone_issues.items())
    }

    # 3. Date checks (created_date)
    date_formats: Counter[str] = Counter()
    date_issues: dict[str, list[str]] = defaultdict(list)
    parsed_lead_dates: dict[str, date] = {}
    for lead_id, raw in zip(leads_df["lead_id"], leads_df["created_date"]):
        fmt_raw = detect_date_format(raw)
        date_formats[fmt_raw] += 1
        d, parse_status, is_ambig = parse_date_strict(raw)
        if is_ambig:
            date_issues["ambiguous_dd_mm_vs_mm_dd"].append(raw)
        if d is None and not is_hidden_null(raw):
            date_issues["unparseable"].append(raw)
        elif d is None:
            date_issues["missing"].append(repr(raw))
        else:
            parsed_lead_dates[lead_id] = d
            if d > as_of:
                date_issues["after_as_of"].append(f"{lead_id}:{raw}")
            if d < date(2020, 1, 1):
                date_issues["absurdly_old_pre_2020"].append(f"{lead_id}:{raw}")

    issues["created_date_formats"] = [
        {"format": fmt, "count": cnt, "pct": pct(cnt, total)}
        for fmt, cnt in date_formats.most_common()
    ]
    issues["created_date_issues"] = {
        key: {"count": len(vals), "pct": pct(len(vals), total), "examples": sample_values(vals)}
        for key, vals in sorted(date_issues.items())
    }

    # 4. Categorical / spelling / casing variants
    cat_cols = ["country", "industry", "lead_status", "source", "owner"]
    categorical_variants: dict[str, Any] = {}
    for col in cat_cols:
        vc = leads_df[col].value_counts()
        variants = [
            {"value": repr(val) if val != val.strip() or val == "" else val, "raw": val, "count": int(cnt), "pct": pct(int(cnt), total)}
            for val, cnt in vc.items()
        ]
        categorical_variants[col] = variants
    categorical_variants["state"] = "column_not_present_in_leads_csv"
    categorical_variants["city"] = "column_not_present_in_leads_csv"
    issues["categorical_variants"] = categorical_variants

    # 5. Duplicates
    exact_dup_mask = leads_df.duplicated(keep=False)
    pk_dup_mask = leads_df.duplicated(subset=["lead_id"], keep=False)
    non_id_cols = [c for c in leads_df.columns if c != "lead_id"]
    exact_except_id_mask = leads_df.duplicated(subset=non_id_cols, keep=False)

    norm_emails = leads_df["email"].map(normalize_email)
    valid_email_mask = norm_emails != ""
    email_groups = leads_df[valid_email_mask].groupby(norm_emails[valid_email_mask])
    dup_email_clusters = {k: g for k, g in email_groups if len(g) > 1}

    # Also check plus-stripped email duplicates
    plus_stripped_emails = norm_emails.map(
        lambda e: re.sub(r"\+[^@]+@", "@", e) if "@" in e else e
    )
    plus_groups = leads_df[valid_email_mask].groupby(plus_stripped_emails[valid_email_mask])
    dup_plus_clusters = {k: g for k, g in plus_groups if len(g) > 1}

    # Phone duplicates (excluding placeholders/too-short like 12345)
    norm_phones = leads_df["phone"].map(lambda p: normalize_phone(p)[1])
    valid_phone_mask = (norm_phones.str.len() >= 10) & (~norm_phones.isin({"1234567890", "0123456789"})) & (
        norm_phones.map(lambda d: len(set(d)) > 1)
    )
    phone_groups = leads_df[valid_phone_mask].groupby(norm_phones[valid_phone_mask])
    dup_phone_clusters = {k: g for k, g in phone_groups if len(g) > 1}

    conflicting_email_dups: list[str] = []
    for email_key, grp in dup_email_clusters.items():
        names = set((grp["first_name"].str.strip().str.lower() + " " + grp["last_name"].str.strip().str.lower()).tolist())
        companies = set(grp["company"].str.strip().str.lower().tolist())
        if len(names) > 1 or len(companies) > 1:
            ids = grp["lead_id"].tolist()
            conflicting_email_dups.append(
                f"{email_key} (ids={ids}, names={sorted(names)}, companies={sorted(companies)})"
            )

    # Union-Find across valid normalized email and valid normalized phone for cluster distribution
    parent = list(range(total))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    email_first_idx: dict[str, int] = {}
    phone_first_idx: dict[str, int] = {}
    for idx in range(total):
        em = norm_emails.iloc[idx]
        if em:
            if em in email_first_idx:
                union(idx, email_first_idx[em])
            else:
                email_first_idx[em] = idx
        ph = norm_phones.iloc[idx]
        if valid_phone_mask.iloc[idx]:
            if ph in phone_first_idx:
                union(idx, phone_first_idx[ph])
            else:
                phone_first_idx[ph] = idx

    uf_clusters: dict[int, list[int]] = defaultdict(list)
    for idx in range(total):
        uf_clusters[find(idx)].append(idx)

    cluster_size_dist = Counter(len(members) for members in uf_clusters.values())
    email_cluster_size_dist = Counter(len(grp) for grp in email_groups)

    # Build survivor map (earliest created_date, tie-break lowest lead_id) for orphan analysis
    survivor_map: dict[str, str] = {}
    non_survivor_ids: set[str] = set()
    for members in uf_clusters.values():
        def sort_key(i: int) -> tuple[date, str]:
            lid = leads_df["lead_id"].iloc[i]
            dt = parsed_lead_dates.get(lid, date.max)
            return (dt, lid)

        ordered = sorted(members, key=sort_key)
        survivor_id = leads_df["lead_id"].iloc[ordered[0]]
        for idx in ordered:
            lid = leads_df["lead_id"].iloc[idx]
            survivor_map[lid] = survivor_id
            if lid != survivor_id:
                non_survivor_ids.add(lid)

    issues["duplicates"] = {
        "exact_duplicate_rows": {
            "count": int(exact_dup_mask.sum()),
            "pct": pct(int(exact_dup_mask.sum()), total),
            "examples": sample_values(leads_df.loc[exact_dup_mask, "lead_id"].tolist()),
        },
        "exact_duplicate_rows_excluding_lead_id": {
            "count": int(exact_except_id_mask.sum()),
            "pct": pct(int(exact_except_id_mask.sum()), total),
            "examples": sample_values(leads_df.loc[exact_except_id_mask, "lead_id"].tolist()),
        },
        "duplicate_primary_keys": {
            "count": int(pk_dup_mask.sum()),
            "pct": pct(int(pk_dup_mask.sum()), total),
            "examples": sample_values(leads_df.loc[pk_dup_mask, "lead_id"].tolist()),
        },
        "duplicate_email_clusters": len(dup_email_clusters),
        "duplicate_email_rows": sum(len(g) for g in dup_email_clusters.values()),
        "duplicate_email_extra_rows": sum(len(g) - 1 for g in dup_email_clusters.values()),
        "duplicate_email_examples": [
            f"{k}: {g['lead_id'].tolist()}" for k, g in list(dup_email_clusters.items())[:5]
        ],
        "duplicate_plus_stripped_email_clusters": len(dup_plus_clusters),
        "duplicate_plus_stripped_email_extra_rows": sum(len(g) - 1 for g in dup_plus_clusters.values()),
        "duplicate_phone_clusters_valid_phones_only": len(dup_phone_clusters),
        "duplicate_phone_rows_valid_phones_only": sum(len(g) for g in dup_phone_clusters.values()),
        "duplicate_phone_examples": [
            f"{k}: {g['lead_id'].tolist()}" for k, g in list(dup_phone_clusters.items())[:5]
        ],
        "conflicting_email_duplicates": {
            "count": len(conflicting_email_dups),
            "pct_of_dup_clusters": pct(len(conflicting_email_dups), len(dup_email_clusters)),
            "examples": conflicting_email_dups[:5],
        },
        "email_cluster_size_distribution": {str(k): v for k, v in sorted(email_cluster_size_dist.items())},
        "combined_email_phone_cluster_size_distribution": {str(k): v for k, v in sorted(cluster_size_dist.items())},
        "combined_unique_entities": len(uf_clusters),
        "combined_non_survivor_lead_ids": len(non_survivor_ids),
    }

    # 6. Numeric / decision fields (company_size)
    comp_issues: dict[str, list[str]] = defaultdict(list)
    comp_nums: list[float] = []
    for lead_id, raw in zip(leads_df["lead_id"], leads_df["company_size"]):
        s = raw.strip()
        if is_hidden_null(s):
            comp_issues["missing"].append(f"{lead_id}:{repr(raw)}")
            continue
        val, flags = parse_amount(s)
        if flags["has_currency_symbol"]:
            comp_issues["currency_symbol"].append(f"{lead_id}:{raw}")
        if flags["has_comma"]:
            comp_issues["has_comma"].append(f"{lead_id}:{raw}")
        if val is None:
            comp_issues["non_numeric"].append(f"{lead_id}:{raw}")
            continue
        comp_nums.append(val)
        if val < 0:
            comp_issues["negative"].append(f"{lead_id}:{raw}")
        elif val == 0:
            comp_issues["zero"].append(f"{lead_id}:{raw}")

    if comp_nums:
        s_comp = pd.Series(comp_nums)
        q1, q3 = float(s_comp.quantile(0.25)), float(s_comp.quantile(0.75))
        iqr = q3 - q1
        upper = q3 + 1.5 * iqr
        outliers = [str(v) for v in comp_nums if v > upper]
        if outliers:
            comp_issues["iqr_high_outliers"] = outliers

    issues["company_size"] = {
        key: {"count": len(vals), "pct": pct(len(vals), total), "examples": sample_values(vals)}
        for key, vals in sorted(comp_issues.items())
    }
    issues["_parsed_lead_dates"] = parsed_lead_dates
    issues["_non_survivor_ids"] = non_survivor_ids
    issues["_survivor_map"] = survivor_map
    return issues


def profile_child_table(
    name: str,
    df: pd.DataFrame,
    pk_col: str,
    date_cols: list[str],
    amount_col: str | None,
    cat_cols: list[str],
    lead_dates: dict[str, date],
    all_lead_ids: set[str],
    non_survivor_ids: set[str],
    as_of: date,
) -> dict[str, Any]:
    """Run all standard profiling checks on a child table."""
    total = len(df)
    res: dict[str, Any] = {}

    # Duplicates
    exact_dups = df.duplicated(keep=False)
    pk_dups = df.duplicated(subset=[pk_col], keep=False)
    res["duplicates"] = {
        "exact_duplicate_rows": {
            "count": int(exact_dups.sum()),
            "pct": pct(int(exact_dups.sum()), total),
            "examples": sample_values(df.loc[exact_dups, pk_col].tolist()),
        },
        "duplicate_primary_keys": {
            "count": int(pk_dups.sum()),
            "pct": pct(int(pk_dups.sum()), total),
            "examples": sample_values(df.loc[pk_dups, pk_col].tolist()),
        },
    }

    # Orphans
    orphan_mask = ~df["lead_id"].isin(all_lead_ids)
    non_survivor_mask = df["lead_id"].isin(non_survivor_ids)
    res["orphans"] = {
        "missing_lead_id_rows": {
            "count": int(orphan_mask.sum()),
            "pct": pct(int(orphan_mask.sum()), total),
            "distinct_orphan_lead_ids": int(df.loc[orphan_mask, "lead_id"].nunique()),
            "examples": sample_values(
                [f"{pk}:{lid}" for pk, lid in zip(df.loc[orphan_mask, pk_col], df.loc[orphan_mask, "lead_id"])]
            ),
        },
        "linked_to_non_survivor_duplicate_lead": {
            "count": int(non_survivor_mask.sum()),
            "pct": pct(int(non_survivor_mask.sum()), total),
            "examples": sample_values(
                [f"{pk}:{lid}" for pk, lid in zip(df.loc[non_survivor_mask, pk_col], df.loc[non_survivor_mask, "lead_id"])]
            ),
        },
    }

    # Dates
    dates_report: dict[str, Any] = {}
    parsed_date_maps: dict[str, dict[int, date]] = {}
    for dcol in date_cols:
        fmts: Counter[str] = Counter()
        d_issues: dict[str, list[str]] = defaultdict(list)
        parsed_col: dict[int, date] = {}
        for idx, (pk, lid, raw) in enumerate(zip(df[pk_col], df["lead_id"], df[dcol])):
            fmts[detect_date_format(raw)] += 1
            d, _, is_ambig = parse_date_strict(raw)
            if is_ambig:
                d_issues["ambiguous_dd_mm_vs_mm_dd"].append(f"{pk}:{raw}")
            if d is None and not is_hidden_null(raw):
                d_issues["unparseable"].append(f"{pk}:{raw}")
            elif d is None:
                d_issues["missing"].append(f"{pk}:{repr(raw)}")
            else:
                parsed_col[idx] = d
                if d > as_of:
                    d_issues["after_as_of"].append(f"{pk}:{raw}")
                if d < date(2020, 1, 1):
                    d_issues["absurdly_old_pre_2020"].append(f"{pk}:{raw}")
                lead_dt = lead_dates.get(lid)
                if lead_dt is not None and d < lead_dt:
                    d_issues["before_lead_created_date"].append(f"{pk}({lid}): {raw} < {lead_dt.isoformat()}")

        parsed_date_maps[dcol] = parsed_col
        dates_report[dcol] = {
            "formats": [{"format": f, "count": c, "pct": pct(c, total)} for f, c in fmts.most_common()],
            "issues": {
                k: {"count": len(v), "pct": pct(len(v), total), "examples": sample_values(v)}
                for k, v in sorted(d_issues.items())
            },
        }
    res["dates"] = dates_report

    # Amounts
    if amount_col:
        amt_issues: dict[str, list[str]] = defaultdict(list)
        nums: list[tuple[int, float, str]] = []
        currency_tokens: Counter[str] = Counter()
        for idx, (pk, raw) in enumerate(zip(df[pk_col], df[amount_col])):
            val, flags = parse_amount(raw)
            for tok in flags["currency_tokens"]:
                currency_tokens[tok] += 1
            if flags["is_null"]:
                amt_issues["missing"].append(f"{pk}:{repr(raw)}")
                continue
            if flags["has_currency_symbol"]:
                amt_issues["has_currency_symbol"].append(f"{pk}:{raw}")
            if flags["has_comma"]:
                amt_issues["has_comma"].append(f"{pk}:{raw}")
            if flags["non_numeric"] or val is None:
                amt_issues["non_numeric"].append(f"{pk}:{raw}")
                continue
            nums.append((idx, val, raw))
            if val < 0:
                amt_issues["negative"].append(f"{pk}:{raw}")
            elif val == 0:
                amt_issues["zero"].append(f"{pk}:{raw}")

        iqr_info: dict[str, Any] = {}
        if nums:
            s_vals = pd.Series([n[1] for n in nums])
            q1, q3 = float(s_vals.quantile(0.25)), float(s_vals.quantile(0.75))
            iqr = q3 - q1
            low_fence, high_fence = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            outliers = [f"{df[pk_col].iloc[i]}:{raw}" for i, v, raw in nums if v < low_fence or v > high_fence]
            iqr_info = {
                "q1": q1,
                "median": float(s_vals.median()),
                "q3": q3,
                "iqr": iqr,
                "low_fence": low_fence,
                "high_fence": high_fence,
                "outlier_count": len(outliers),
                "outlier_pct": pct(len(outliers), total),
                "outlier_examples": sample_values(outliers),
            }

        res["amount"] = {
            "currency_tokens": dict(currency_tokens),
            "issues": {
                k: {"count": len(v), "pct": pct(len(v), total), "examples": sample_values(v)}
                for k, v in sorted(amt_issues.items())
            },
            "iqr_summary": iqr_info,
        }

    # Categorical fields
    cat_report: dict[str, Any] = {}
    for col in cat_cols:
        vc = df[col].value_counts()
        dict_key = f"{name}.{col}"
        allowed = EXPECTED_CATEGORIES.get(dict_key, set())
        allowed_lower = {a.lower(): a for a in allowed}
        not_in_dict: list[str] = []
        case_mismatch: list[str] = []
        for val in df[col]:
            s = val.strip()
            if is_hidden_null(s):
                continue
            if allowed and s not in allowed:
                if s.lower() in allowed_lower:
                    case_mismatch.append(val)
                else:
                    not_in_dict.append(val)

        cat_report[col] = {
            "variants": [
                {"value": repr(v) if v != v.strip() or v == "" else v, "raw": v, "count": int(c), "pct": pct(int(c), total)}
                for v, c in vc.items()
            ],
            "case_inconsistent_with_dictionary": {
                "count": len(case_mismatch),
                "pct": pct(len(case_mismatch), total),
                "examples": sample_values(case_mismatch),
            },
            "not_in_dictionary": {
                "count": len(not_in_dict),
                "pct": pct(len(not_in_dict), total),
                "examples": sample_values(not_in_dict),
            },
        }
    res["categorical"] = cat_report

    # Table-specific logical inconsistencies
    logic: dict[str, Any] = {}
    if name == "opportunities":
        won_no_amt: list[str] = []
        closed_future_close: list[str] = []
        for idx, row in df.iterrows():
            st = row["stage"].strip().lower()
            val, _ = parse_amount(row["amount"])
            if st == "closed won" and (val is None or val <= 0):
                won_no_amt.append(f"{row['opp_id']}:amount={repr(row['amount'])}")
            if st in {"closed won", "closed lost"}:
                cd = parsed_date_maps["close_date"].get(idx)
                if cd and cd > as_of:
                    closed_future_close.append(f"{row['opp_id']}:{row['stage']}:{row['close_date']}")
        logic["won_opportunity_without_positive_amount"] = {
            "count": len(won_no_amt),
            "pct": pct(len(won_no_amt), total),
            "examples": sample_values(won_no_amt),
        }
        logic["closed_opportunity_with_future_close_date"] = {
            "count": len(closed_future_close),
            "pct": pct(len(closed_future_close), total),
            "examples": sample_values(closed_future_close),
        }

    elif name == "orders":
        no_end_date: list[str] = []
        end_before_start: list[str] = []
        for idx, row in df.iterrows():
            od = parsed_date_maps["order_date"].get(idx)
            ed = parsed_date_maps["contract_end_date"].get(idx)
            if is_hidden_null(row["contract_end_date"]):
                no_end_date.append(f"{row['order_id']}:end={repr(row['contract_end_date'])}")
            elif od and ed and ed < od:
                end_before_start.append(f"{row['order_id']}:order={row['order_date']} end={row['contract_end_date']}")
        logic["order_without_contract_end_date"] = {
            "count": len(no_end_date),
            "pct": pct(len(no_end_date), total),
            "examples": sample_values(no_end_date),
        }
        logic["contract_end_before_order_date"] = {
            "count": len(end_before_start),
            "pct": pct(len(end_before_start), total),
            "examples": sample_values(end_before_start),
        }
        logic["note_order_status_column"] = "orders.csv has no status column in raw extract"

    elif name == "tickets":
        logic["note_closed_date_column"] = (
            "tickets.csv has no closed_date column in raw extract, so closed-without-closed_date, "
            "open-with-closed_date, and closed-before-opened cannot be evaluated directly."
        )

    res["logical_inconsistencies"] = logic
    return res


def profile_cross_file(
    tables: dict[str, pd.DataFrame],
    survivor_map: dict[str, str],
    as_of: date,
) -> dict[str, Any]:
    """Compute cross-file coverage, renewal windows, risk overlap, and activity frequencies."""
    leads = tables["leads"]
    activities = tables["activities"]
    opportunities = tables["opportunities"]
    orders = tables["orders"]
    tickets = tables["tickets"]

    lead_ids = set(leads["lead_id"])
    n_leads = len(leads)

    # Raw lead_id coverage
    act_leads = set(activities["lead_id"])
    opp_leads = set(opportunities["lead_id"])
    ord_leads = set(orders["lead_id"])
    tkt_leads = set(tickets["lead_id"])

    zero_act = sorted(lead_ids - act_leads)
    zero_opp = sorted(lead_ids - opp_leads)
    zero_ord = sorted(lead_ids - ord_leads)
    zero_tkt = sorted(lead_ids - tkt_leads)

    # Also check deduplicated cluster level
    unique_survivors = set(survivor_map.values())
    n_entities = len(unique_survivors)
    act_ent = {survivor_map.get(lid, lid) for lid in act_leads if lid in survivor_map}
    opp_ent = {survivor_map.get(lid, lid) for lid in opp_leads if lid in survivor_map}
    ord_ent = {survivor_map.get(lid, lid) for lid in ord_leads if lid in survivor_map}
    tkt_ent = {survivor_map.get(lid, lid) for lid in tkt_leads if lid in survivor_map}

    # Customers (have orders) without lead record
    orphan_order_rows = orders[~orders["lead_id"].isin(lead_ids)]
    orphan_order_leads = sorted(orphan_order_rows["lead_id"].unique().tolist())

    # Contract expiration buckets relative to as_of (2026-11-16)
    expired_orders: list[str] = []
    within_30: list[str] = []
    within_60: list[str] = []
    within_90: list[str] = []
    within_90_leads: set[str] = set()
    within_90_entities: set[str] = set()

    for _, row in orders.iterrows():
        ed, _, _ = parse_date_strict(row["contract_end_date"])
        if ed is None:
            continue
        delta = (ed - as_of).days
        tag = f"{row['order_id']}({row['lead_id']}): {ed.isoformat()} (delta={delta}d)"
        if delta < 0:
            expired_orders.append(tag)
        elif 0 <= delta <= 90:
            within_90.append(tag)
            within_90_leads.add(row["lead_id"])
            within_90_entities.add(survivor_map.get(row["lead_id"], row["lead_id"]))
            if delta <= 30:
                within_30.append(tag)
            if delta <= 60:
                within_60.append(tag)

    # Open/Pending/Escalated High-severity tickets
    open_high_ticket_leads: set[str] = set()
    open_high_ticket_entities: set[str] = set()
    for _, row in tickets.iterrows():
        st = row["status"].strip().lower()
        sev = row["severity"].strip().lower()
        if st != "closed" and sev == "high":
            open_high_ticket_leads.add(row["lead_id"])
            open_high_ticket_entities.add(survivor_map.get(row["lead_id"], row["lead_id"]))

    overlap_raw_leads = sorted(within_90_leads & open_high_ticket_leads)
    overlap_entities = sorted(within_90_entities & open_high_ticket_entities)

    # Activity type frequencies
    act_counts = activities["activity_type"].value_counts()
    act_total = len(activities)
    activity_freq = []
    for act_type, cnt in act_counts.items():
        distinct_leads = int(activities.loc[activities["activity_type"] == act_type, "lead_id"].nunique())
        activity_freq.append(
            {
                "activity_type": act_type,
                "count": int(cnt),
                "pct": pct(int(cnt), act_total),
                "distinct_raw_leads": distinct_leads,
            }
        )

    # Also check Closed Won opp vs orders alignment and lead_status == Converted vs orders
    won_opp_leads = {
        row["lead_id"]
        for _, row in opportunities.iterrows()
        if row["stage"].strip().lower() == "closed won"
    }
    converted_leads = {
        row["lead_id"]
        for _, row in leads.iterrows()
        if row["lead_status"].strip().lower() == "converted"
    }

    return {
        "leads_with_zero_children_raw_lead_id": {
            "zero_activities": {"count": len(zero_act), "pct": pct(len(zero_act), n_leads), "examples": zero_act[:5]},
            "zero_opportunities": {"count": len(zero_opp), "pct": pct(len(zero_opp), n_leads), "examples": zero_opp[:5]},
            "zero_orders": {"count": len(zero_ord), "pct": pct(len(zero_ord), n_leads), "examples": zero_ord[:5]},
            "zero_tickets": {"count": len(zero_tkt), "pct": pct(len(zero_tkt), n_leads), "examples": zero_tkt[:5]},
        },
        "leads_with_zero_children_deduped_entities": {
            "total_unique_entities": n_entities,
            "zero_activities": {"count": n_entities - len(act_ent), "pct": pct(n_entities - len(act_ent), n_entities)},
            "zero_opportunities": {"count": n_entities - len(opp_ent), "pct": pct(n_entities - len(opp_ent), n_entities)},
            "zero_orders": {"count": n_entities - len(ord_ent), "pct": pct(n_entities - len(ord_ent), n_entities)},
            "zero_tickets": {"count": n_entities - len(tkt_ent), "pct": pct(n_entities - len(tkt_ent), n_entities)},
        },
        "customers_with_no_lead_record": {
            "orphan_order_rows": len(orphan_order_rows),
            "distinct_customer_ids_missing_lead": len(orphan_order_leads),
            "examples": orphan_order_leads[:5],
        },
        "contract_expiration_relative_to_as_of": {
            "as_of": as_of.isoformat(),
            "already_expired": {"count": len(expired_orders), "pct": pct(len(expired_orders), len(orders)), "examples": expired_orders[:5]},
            "ending_within_30_days": {"count": len(within_30), "pct": pct(len(within_30), len(orders)), "examples": within_30[:5]},
            "ending_within_60_days_cumulative": {"count": len(within_60), "pct": pct(len(within_60), len(orders)), "examples": within_60[:5]},
            "ending_within_90_days_cumulative": {"count": len(within_90), "pct": pct(len(within_90), len(orders)), "examples": within_90[:5]},
        },
        "open_high_sev_ticket_and_renewal_within_90d": {
            "raw_lead_id_match_count": len(overlap_raw_leads),
            "raw_lead_ids": overlap_raw_leads[:5],
            "deduped_entity_match_count": len(overlap_entities),
            "deduped_entity_survivor_ids": overlap_entities[:5],
        },
        "activity_type_frequencies": activity_freq,
        "status_alignment_checks": {
            "closed_won_opp_leads_without_order": sorted(won_opp_leads - ord_leads)[:10],
            "closed_won_opp_leads_without_order_count": len(won_opp_leads - ord_leads),
            "order_leads_without_closed_won_opp_count": len((ord_leads & lead_ids) - won_opp_leads),
            "order_leads_without_closed_won_opp_examples": sorted((ord_leads & lead_ids) - won_opp_leads)[:5],
            "converted_status_leads_without_order_count": len(converted_leads - ord_leads),
            "converted_status_leads_without_order_examples": sorted(converted_leads - ord_leads)[:5],
            "order_leads_not_marked_converted_count": len((ord_leads & lead_ids) - converted_leads),
            "order_leads_not_marked_converted_examples": sorted((ord_leads & lead_ids) - converted_leads)[:5],
        },
    }


def format_markdown(report: dict[str, Any]) -> str:
    """Render the profiling JSON dict into a clear, readable Markdown report."""
    lines: list[str] = []
    lines.append(f"# CRM Lifecycle ETL — Raw Data Profiling Report")
    lines.append("")
    lines.append(f"- **Reference date (`--as-of`)**: `{report['as_of']}`")
    lines.append(f"- **Read mode**: `pandas.read_csv(..., dtype=str, keep_default_na=False)` (no silent coercion)")
    lines.append("")

    # 1. File overview table
    lines.append("## 1. File Overview")
    lines.append("")
    lines.append("| File | Size (bytes) | Encoding | Delimiter | Rows | Cols | Blank Rows |")
    lines.append("|---|---:|---|---|---:|---:|---:|")
    for fname in RAW_FILES:
        meta = report["files"][fname]["metadata"]
        shape = report["files"][fname]["shape"]
        lines.append(
            f"| `{fname}` | {meta['size_bytes']} | {meta['encoding']} | `{meta['delimiter']}` | "
            f"{shape['rows']} | {shape['columns']} | {meta['completely_blank_rows']} |"
        )
    lines.append("")

    # 2. Per-file column profiles
    lines.append("## 2. Per-File Column Profiles")
    lines.append("")
    for fname in RAW_FILES:
        f_rep = report["files"][fname]
        lines.append(f"### `{fname}` ({f_rep['shape']['rows']} rows × {f_rep['shape']['columns']} cols)")
        lines.append("")
        lines.append("| Column | Empty | WS-Only | Hidden Null | Total Null (%) | Lead/Trail WS | Distinct (non-null) | Min | Max | Top 3 Values |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---|---|---|")
        for col, cstat in f_rep["columns"].items():
            top3 = ", ".join(f"`{t['value']}` ({t['count']})" for t in cstat["top_10"][:3])
            lines.append(
                f"| `{col}` | {cstat['empty_count']} | {cstat['whitespace_only_count']} | "
                f"{cstat['hidden_null_count']} | {cstat['total_null_or_hidden']} ({cstat['total_null_pct']}%) | "
                f"{cstat['leading_trailing_ws_count']} | {cstat['distinct_non_null']} | "
                f"{cstat['min']} | {cstat['max']} | {top3} |"
            )
        lines.append("")

    # 3. Leads deep dive
    leads_rep = report["leads_checks"]
    lines.append("## 3. Leads Profiling (`leads.csv`)")
    lines.append("")
    for section_title, section_key in [
        ("Email Issues", "email"),
        ("Phone Issues", "phone_issues"),
        ("Created Date Issues", "created_date_issues"),
        ("Company Size Issues", "company_size"),
    ]:
        lines.append(f"### {section_title}")
        sec = leads_rep[section_key]
        if not sec:
            lines.append("- None found.")
        else:
            for k, v in sec.items():
                lines.append(f"- **{k}**: {v['count']} ({v['pct']}%) — examples: `{v['examples']}`")
        lines.append("")

    lines.append("### Phone Formats Present")
    for item in leads_rep["phone_formats"]:
        lines.append(f"- `{item['format']}`: {item['count']} ({item['pct']}%)")
    lines.append("")

    lines.append("### Created Date Formats Present")
    for item in leads_rep["created_date_formats"]:
        lines.append(f"- `{item['format']}`: {item['count']} ({item['pct']}%)")
    lines.append("")

    lines.append("### Categorical Variants (`country`, `industry`, `lead_status`, `source`, `owner`)")
    for col in ["country", "industry", "lead_status", "source", "owner"]:
        lines.append(f"- **`{col}`**: " + ", ".join(f"`{v['value']}`={v['count']}" for v in leads_rep["categorical_variants"][col]))
    lines.append("- **`state` / `city`**: Not present in `leads.csv`.")
    lines.append("")

    dups = leads_rep["duplicates"]
    lines.append("### Lead Duplicates")
    lines.append(f"- Exact duplicate rows: {dups['exact_duplicate_rows']['count']} ({dups['exact_duplicate_rows']['pct']}%)")
    lines.append(f"- Exact duplicate rows (excluding `lead_id`): {dups['exact_duplicate_rows_excluding_lead_id']['count']}")
    lines.append(f"- Duplicate primary keys (`lead_id`): {dups['duplicate_primary_keys']['count']}")
    lines.append(
        f"- Duplicate normalised email clusters: {dups['duplicate_email_clusters']} clusters "
        f"({dups['duplicate_email_rows']} rows, {dups['duplicate_email_extra_rows']} extra) — examples: `{dups['duplicate_email_examples']}`"
    )
    lines.append(
        f"- Duplicate plus-stripped email clusters: {dups['duplicate_plus_stripped_email_clusters']} clusters "
        f"({dups['duplicate_plus_stripped_email_extra_rows']} extra)"
    )
    lines.append(
        f"- Duplicate valid normalised phone clusters: {dups['duplicate_phone_clusters_valid_phones_only']} clusters "
        f"({dups['duplicate_phone_rows_valid_phones_only']} rows) — examples: `{dups['duplicate_phone_examples']}`"
    )
    lines.append(
        f"- Conflicting email duplicates (different name or company): {dups['conflicting_email_duplicates']['count']} "
        f"({dups['conflicting_email_duplicates']['pct_of_dup_clusters']}% of dup clusters) — examples: `{dups['conflicting_email_duplicates']['examples']}`"
    )
    lines.append(f"- Combined email+phone cluster size distribution: `{dups['combined_email_phone_cluster_size_distribution']}`")
    lines.append(f"- Combined unique entities: {dups['combined_unique_entities']} (non-survivor `lead_id`s: {dups['combined_non_survivor_lead_ids']})")
    lines.append("")

    # 4. Child tables
    lines.append("## 4. Child Tables (`activities`, `opportunities`, `orders`, `tickets`)")
    lines.append("")
    for tname in ["activities", "opportunities", "orders", "tickets"]:
        trep = report["child_checks"][tname]
        lines.append(f"### `{tname}.csv`")
        lines.append(
            f"- PK duplicates: {trep['duplicates']['duplicate_primary_keys']['count']} | "
            f"Exact row duplicates: {trep['duplicates']['exact_duplicate_rows']['count']} "
            f"(examples: `{trep['duplicates']['exact_duplicate_rows']['examples']}`)"
        )
        lines.append(
            f"- Orphans (missing `lead_id` in `leads.csv`): {trep['orphans']['missing_lead_id_rows']['count']} "
            f"({trep['orphans']['missing_lead_id_rows']['pct']}%) across "
            f"{trep['orphans']['missing_lead_id_rows']['distinct_orphan_lead_ids']} distinct `lead_id`s — "
            f"examples: `{trep['orphans']['missing_lead_id_rows']['examples']}`"
        )
        lines.append(
            f"- Linked to non-survivor duplicate `lead_id`: {trep['orphans']['linked_to_non_survivor_duplicate_lead']['count']} "
            f"({trep['orphans']['linked_to_non_survivor_duplicate_lead']['pct']}%) — "
            f"examples: `{trep['orphans']['linked_to_non_survivor_duplicate_lead']['examples']}`"
        )
        for dcol, dinfo in trep["dates"].items():
            lines.append(f"- Dates (`{dcol}`) formats: `{dinfo['formats']}`")
            if dinfo["issues"]:
                for ik, iv in dinfo["issues"].items():
                    lines.append(f"  - {ik}: {iv['count']} ({iv['pct']}%) — examples: `{iv['examples']}`")
            else:
                lines.append("  - Issues: none found.")
        if "amount" in trep:
            amt = trep["amount"]
            lines.append(f"- Amount currency tokens: `{amt['currency_tokens']}` | IQR summary: `{amt['iqr_summary']}`")
            for ik, iv in amt["issues"].items():
                lines.append(f"  - {ik}: {iv['count']} ({iv['pct']}%) — examples: `{iv['examples']}`")
        for ccol, cinfo in trep["categorical"].items():
            lines.append(
                f"- Categorical `{ccol}` variants: "
                + ", ".join(f"`{v['value']}`={v['count']}" for v in cinfo["variants"])
            )
            lines.append(
                f"  - Case inconsistent with dictionary: {cinfo['case_inconsistent_with_dictionary']['count']} | "
                f"Not in dictionary: {cinfo['not_in_dictionary']['count']} "
                f"(examples: `{cinfo['not_in_dictionary']['examples']}`)"
            )
        lines.append(f"- Logical checks: `{trep['logical_inconsistencies']}`")
        lines.append("")

    # 5. Cross-file
    cf = report["cross_file"]
    lines.append("## 5. Cross-File Checks")
    lines.append("")
    lines.append("### Zero-Child Counts (Raw `lead_id` vs Deduped Entity)")
    for k, v in cf["leads_with_zero_children_raw_lead_id"].items():
        dk = cf["leads_with_zero_children_deduped_entities"][k]
        lines.append(f"- **{k}**: {v['count']} raw leads ({v['pct']}%) | {dk['count']} deduped entities ({dk['pct']}%)")
    lines.append(
        f"- **Customers with orders but no lead record**: {cf['customers_with_no_lead_record']['orphan_order_rows']} order rows / "
        f"{cf['customers_with_no_lead_record']['distinct_customer_ids_missing_lead']} distinct IDs — "
        f"examples: `{cf['customers_with_no_lead_record']['examples']}`"
    )
    exp = cf["contract_expiration_relative_to_as_of"]
    lines.append(
        f"- **Contract expirations (vs `{exp['as_of']}`)**: expired={exp['already_expired']['count']}, "
        f"<=30d={exp['ending_within_30_days']['count']}, "
        f"<=60d={exp['ending_within_60_days_cumulative']['count']}, "
        f"<=90d={exp['ending_within_90_days_cumulative']['count']}"
    )
    ov = cf["open_high_sev_ticket_and_renewal_within_90d"]
    lines.append(
        f"- **Open High-sev ticket + contract ending <=90d**: "
        f"raw_lead_id={ov['raw_lead_id_match_count']} (`{ov['raw_lead_ids']}`), "
        f"deduped_entity={ov['deduped_entity_match_count']} (`{ov['deduped_entity_survivor_ids']}`)"
    )
    lines.append("")
    lines.append("### Activity Type Frequencies")
    for item in cf["activity_type_frequencies"]:
        lines.append(
            f"- `{item['activity_type']}`: {item['count']} ({item['pct']}%) across {item['distinct_raw_leads']} distinct raw leads"
        )
    lines.append("")
    lines.append("### Cross-Table Status Alignment")
    for k, v in cf["status_alignment_checks"].items():
        lines.append(f"- **{k}**: `{v}`")
    lines.append("")
    return "\n".join(lines)


def run_profiling(raw_dir: Path, out_dir: Path, as_of: date) -> dict[str, Any]:
    """Run all read-only profiling checks and write MD + JSON outputs."""
    tables: dict[str, pd.DataFrame] = {}
    file_reports: dict[str, Any] = {}

    for fname in RAW_FILES:
        fpath = raw_dir / fname
        meta = inspect_file_metadata(fpath)
        df = load_raw_csv(fpath)
        key = fname.replace(".csv", "")
        tables[key] = df
        file_reports[fname] = {
            "metadata": meta,
            "shape": {"rows": int(len(df)), "columns": int(len(df.columns))},
            "columns": profile_columns(df),
        }

    leads_checks = profile_leads(tables["leads"], as_of)
    lead_dates: dict[str, date] = leads_checks.pop("_parsed_lead_dates")
    non_survivor_ids: set[str] = leads_checks.pop("_non_survivor_ids")
    survivor_map: dict[str, str] = leads_checks.pop("_survivor_map")
    all_lead_ids = set(tables["leads"]["lead_id"])

    child_specs = [
        ("activities", "activity_id", ["activity_date"], None, ["activity_type"]),
        ("opportunities", "opp_id", ["close_date"], "amount", ["stage"]),
        ("orders", "order_id", ["order_date", "contract_end_date"], "amount", []),
        ("tickets", "ticket_id", ["opened_date"], None, ["status", "severity"]),
    ]
    child_checks: dict[str, Any] = {}
    for tname, pk, dcols, acol, ccols in child_specs:
        child_checks[tname] = profile_child_table(
            name=tname,
            df=tables[tname],
            pk_col=pk,
            date_cols=dcols,
            amount_col=acol,
            cat_cols=ccols,
            lead_dates=lead_dates,
            all_lead_ids=all_lead_ids,
            non_survivor_ids=non_survivor_ids,
            as_of=as_of,
        )

    cross_file = profile_cross_file(tables, survivor_map, as_of)

    report = {
        "as_of": as_of.isoformat(),
        "files": file_reports,
        "leads_checks": leads_checks,
        "child_checks": child_checks,
        "cross_file": cross_file,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "data_profile.json").open("w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(report, indent=2))
    with (out_dir / "data_profile.md").open("w", encoding="utf-8", newline="\n") as f:
        f.write(format_markdown(report))
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Read-only CRM raw data profiler.")
    parser.add_argument(
        "--as-of",
        default="2026-11-16",
        help="Reference 'today' date in YYYY-MM-DD format (never read from system clock).",
    )
    parser.add_argument(
        "--raw-dir",
        default="data/raw",
        help="Directory containing raw CSV extracts.",
    )
    parser.add_argument(
        "--out-dir",
        default="profiling",
        help="Directory where data_profile.md and data_profile.json will be written.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    as_of = date.fromisoformat(args.as_of)
    project_root = Path(__file__).resolve().parent.parent
    raw_dir = (project_root / args.raw_dir) if not Path(args.raw_dir).is_absolute() else Path(args.raw_dir)
    out_dir = (project_root / args.out_dir) if not Path(args.out_dir).is_absolute() else Path(args.out_dir)
    report = run_profiling(raw_dir=raw_dir, out_dir=out_dir, as_of=as_of)
    print(f"Profiling complete (as_of={report['as_of']}). Wrote {out_dir / 'data_profile.md'} and {out_dir / 'data_profile.json'}")


if __name__ == "__main__":
    main()

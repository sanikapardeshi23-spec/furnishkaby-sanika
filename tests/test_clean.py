"""Unit tests for Step 3 cleaning rules (src/clean.py)."""

from datetime import date
from pathlib import Path

from src.clean import (
    clean_all,
    clean_amount,
    clean_canonical_value,
    clean_email,
    clean_phone,
    clean_text,
    parse_date,
)
from src.config import load_rules
from src.extract import extract_all


AS_OF = date(2026, 11, 16)


def test_clean_text_whitespace_and_hidden_nulls():
    val, flags = clean_text("  N/A ")
    assert val is None
    assert "TRIM_WHITESPACE" in flags
    assert "HIDDEN_NULL_TO_NULL" in flags

    for token in ("null", "none", "-", "?", "unknown", ""):
        v, _ = clean_text(token)
        assert v is None


def test_clean_email_valid_and_quarantined():
    email, flags, err = clean_email("  HANA.PATEL@BRIGHT-WORKS-57.EXAMPLE.COM ")
    assert err is None
    assert email == "hana.patel@bright-works-57.example.com"
    assert "TRIM_WHITESPACE" in flags
    assert "UNNORMALISED_EMAIL" in flags

    for bad in ("", "no-at-sign.com", "john.doe@@mail.com", "a@b", "x y@z.com"):
        val, _, err = clean_email(bad)
        assert val is None
        assert err is not None
        assert err[0] in {"MISSING_EMAIL_ANON", "INVALID_EMAIL"}


def test_clean_phone_e164_india_default_and_placeholders():
    ph, flags = clean_phone("+91 9877834855", "India")
    assert ph == "+919877834855"
    assert "UNNORMALISED_PHONE" in flags

    us_ph, _ = clean_phone("(885) 555-6147", "USA")
    assert us_ph == "+18855556147"

    bare_in, _ = clean_phone("9876543210", None)
    assert bare_in == "+919876543210"

    bad_ph, flags = clean_phone("12345", "India")
    assert bad_ph is None
    assert "INVALID_PHONE_PLACEHOLDER" in flags


def test_parse_date_formats_ambiguity_and_future():
    d1, f1, e1 = parse_date("25-Dec-2026", AS_OF, allow_future=True)
    assert e1 is None and d1 == date(2026, 12, 25) and "MIXED_DATE_FORMAT" in f1

    d2, f2, e2 = parse_date("01/09/2026", AS_OF)
    assert e2 is None and d2 == date(2026, 9, 1) and "AMBIGUOUS_DATE" in f2

    d3, _, e3 = parse_date("2026-12-23", AS_OF, allow_future=False, future_reason_code="FUTURE_ACTIVITY_DATE")
    assert d3 is None and e3 is not None and e3[0] == "FUTURE_ACTIVITY_DATE"

    d4, _, e4 = parse_date("32/13/2026", AS_OF)
    assert d4 is None and e4 is not None and e4[0] == "INVALID_DATE"


def test_clean_amount_and_canonical_maps():
    amt, flags, err = clean_amount("$60,000")
    assert err is None and amt == 60000.0 and "FORMATTED_AMOUNT" in flags

    _, _, neg_err = clean_amount("-500")
    assert neg_err is not None and neg_err[0] == "INVALID_AMOUNT"

    root = Path(__file__).resolve().parent.parent
    rules = load_rules(root / "config" / "rules.yaml")
    c_val, c_flags, c_err = clean_canonical_value("india", rules["canonical_maps"]["country"], unnormalised_flag="UNNORMALISED_COUNTRY")
    assert c_err is None and c_val == "India" and "UNNORMALISED_COUNTRY" in c_flags


def test_clean_all_real_data_reconciles():
    root = Path(__file__).resolve().parent.parent
    rules = load_rules(root / "config" / "rules.yaml")
    raw = extract_all(root / "data" / "raw")
    cleaned, rejects = clean_all(raw, rules, AS_OF)
    assert len(cleaned["leads"]) == 250
    assert len(rejects[rejects["source_file"] == "leads.csv"]) == 9
    assert len(cleaned["activities"]) == 959
    assert len(rejects[rejects["source_file"] == "activities.csv"]) == 4

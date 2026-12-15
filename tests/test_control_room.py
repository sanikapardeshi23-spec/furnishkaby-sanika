"""Tests for Step 7 self-contained offline Control Room HTML (src/control_room.py)."""

import json
import re
from datetime import date
from pathlib import Path

from src.control_room import generate_control_room, render_control_room_html
from src.pipeline import run_pipeline

AS_OF = date(2026, 11, 16)


def test_control_room_offline_and_valid_json(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "cr.duckdb"
    out_dir = tmp_path / "out"
    run_pipeline(
        as_of=AS_OF,
        db_path=db_path,
        out_dir=out_dir,
        rules_path=root / "config" / "rules.yaml",
        raw_dir=root / "data" / "raw",
        schema_path=root / "sql" / "schema.sql",
    )

    html_path = out_dir / "control_room.html"
    generate_control_room(db_path=db_path, out_path=html_path, as_of=AS_OF, rules_version="v1.0")
    html_text = html_path.read_text(encoding="utf-8")

    # Zero external http/https resource references
    assert "http://" not in html_text
    assert "https://" not in html_text
    assert "Synthetic data - do not share publicly" in html_text
    assert "prefers-color-scheme: dark" in html_text

    # Embedded JSON parses cleanly
    match = re.search(r'<script id="crm-data" type="application/json">(.*?)</script>', html_text, re.DOTALL)
    assert match is not None
    payload = json.loads(match.group(1).replace("<\\/", "</"))
    assert payload["meta"]["clean_leads"] == 240
    assert len(payload["leads"]) == 240


def test_control_room_escapes_script_tags_in_lead_name():
    xss_name = "Alice <script>alert('xss')</script> Bob"
    payload = {
        "meta": {
            "as_of_date": "2026-11-16",
            "rules_version": "v1.0",
            "run_id": "run_test",
            "run_status": "SUCCESS",
            "raw_leads": 1,
            "clean_leads": 1,
            "duplicates_merged": 0,
            "total_rejects": 0,
            "avg_trust_score": 100.0,
        },
        "stage_funnel": [{"stage": "SQL", "count": 1, "pct": 100.0}],
        "workload": [{"team": "Inside Sales", "P1": 0, "P2": 1, "P3": 0, "P4": 0, "total": 1}],
        "rejects_summary": [],
        "run_health": [],
        "rule_impact": [],
        "teams": ["Inside Sales"],
        "leads": [
            {
                "lead_id": "L0001",
                "name": xss_name,
                "company": "Test",
                "stage": "SQL",
                "team": "Inside Sales",
                "priority": "P2",
                "priority_score": 70.0,
                "queue_rank": 1,
                "score": 65,
                "trust_score": 100,
                "trust_breakdown": "[]",
                "reason": "Score 65",
                "why_not": "",
            }
        ],
        "traces": {},
    }
    html_text = render_control_room_html(payload)
    # The raw closing </script> must be escaped inside the JSON block so the browser
    # never closes <script id="crm-data"> early; rendering uses textContent only.
    assert "<script>alert('xss')</script>" not in html_text
    assert "<\\/script>" in html_text
    assert "innerHTML" not in html_text

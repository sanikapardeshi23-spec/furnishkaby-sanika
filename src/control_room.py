"""Generate a single self-contained offline Control Room HTML dashboard (Step 7).

Zero external scripts, fonts, stylesheets, images, network calls, or logins.
All CRM data is embedded as escaped JSON inside the HTML and rendered strictly
via DOM textContent to prevent HTML/script injection. Supports system light
and dark themes via CSS custom properties and prefers-color-scheme.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.sensitivity import compute_fragility_summary


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Furnishka CRM Lifecycle Control Room</title>
  <style>
    :root {
      --bg: #f6f8fa;
      --surface: #ffffff;
      --surface-alt: #f0f3f7;
      --border: #d0d7de;
      --text: #1f2328;
      --muted: #59636e;
      --accent: #0969da;
      --accent-soft: #ddf4ff;
      --ok: #1a7f37;
      --warn: #9a6700;
      --warn-bg: #fff8c5;
      --danger: #cf222e;
      --danger-bg: #ffebe9;
      --p1: #cf222e;
      --p2: #9a6700;
      --p3: #0969da;
      --p4: #59636e;
      --radius: 10px;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --bg: #0d1117;
        --surface: #161b22;
        --surface-alt: #1f242c;
        --border: #30363d;
        --text: #e6edf3;
        --muted: #9198a1;
        --accent: #4493f8;
        --accent-soft: #12263f;
        --ok: #3fb950;
        --warn: #d29922;
        --warn-bg: #2e2410;
        --danger: #f85149;
        --danger-bg: #3b1719;
        --p1: #f85149;
        --p2: #d29922;
        --p3: #4493f8;
        --p4: #9198a1;
      }
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }
    .notice-bar {
      background: var(--warn-bg);
      color: var(--warn);
      text-align: center;
      font-weight: 600;
      font-size: 0.875rem;
      padding: 0.45rem 1rem;
      border-bottom: 1px solid var(--border);
    }
    .container {
      max-width: 1280px;
      margin: 0 auto;
      padding: 1.25rem 1rem 3rem;
    }
    header.top-header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: flex-start;
      gap: 1rem;
      margin-bottom: 1.25rem;
    }
    h1 { margin: 0 0 0.25rem; font-size: 1.5rem; }
    h2 { margin: 0 0 0.75rem; font-size: 1.1rem; }
    .meta-pills { display: flex; flex-wrap: wrap; gap: 0.5rem; }
    .pill {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 0.25rem 0.75rem;
      font-size: 0.85rem;
      color: var(--muted);
    }
    .pill strong { color: var(--text); }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 0.75rem;
      margin-bottom: 1.25rem;
    }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1rem;
      margin-bottom: 1rem;
    }
    .kpi-card { margin-bottom: 0; }
    .kpi-label { font-size: 0.8rem; color: var(--muted); }
    .kpi-value { font-size: 1.65rem; font-weight: 700; margin-top: 0.15rem; }
    .grid-2 {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
      gap: 1rem;
    }
    .funnel-row {
      display: grid;
      grid-template-columns: 175px 1fr 75px;
      align-items: center;
      gap: 0.6rem;
      margin-bottom: 0.45rem;
      font-size: 0.875rem;
    }
    .bar-track {
      background: var(--surface-alt);
      border-radius: 6px;
      height: 16px;
      overflow: hidden;
    }
    .bar-fill {
      background: var(--accent);
      height: 100%;
      border-radius: 6px;
    }
    .table-wrap { overflow-x: auto; }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.85rem;
    }
    th, td {
      text-align: left;
      padding: 0.45rem 0.55rem;
      border-bottom: 1px solid var(--border);
      vertical-align: top;
    }
    th {
      color: var(--muted);
      font-weight: 600;
      background: var(--surface-alt);
      white-space: nowrap;
    }
    .num { text-align: right; font-variant-numeric: tabular-nums; }
    .badge {
      display: inline-block;
      padding: 0.1rem 0.45rem;
      border-radius: 999px;
      font-size: 0.75rem;
      font-weight: 600;
      border: 1px solid var(--border);
    }
    .badge-P1 { color: var(--p1); border-color: var(--p1); }
    .badge-P2 { color: var(--p2); border-color: var(--p2); }
    .badge-P3 { color: var(--p3); border-color: var(--p3); }
    .badge-P4 { color: var(--p4); border-color: var(--p4); }
    .badge-WARN { background: var(--danger-bg); color: var(--danger); border-color: var(--danger); }
    .badge-OK { color: var(--ok); border-color: var(--ok); }
    .badge-NO_BASELINE { color: var(--muted); }
    .controls {
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem;
      margin-bottom: 0.75rem;
      align-items: center;
    }
    label { font-size: 0.85rem; font-weight: 600; }
    select, input[type="search"], button {
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 0.4rem 0.65rem;
      font-size: 0.875rem;
    }
    select:focus, input:focus, button:focus {
      outline: 2px solid var(--accent);
      outline-offset: 1px;
    }
    button.inspect-btn {
      cursor: pointer;
      background: var(--accent-soft);
      color: var(--accent);
      border-color: var(--accent);
      font-weight: 600;
    }
    .trace-box {
      margin-top: 0.75rem;
      padding: 0.75rem;
      background: var(--surface-alt);
      border-radius: 8px;
      border: 1px solid var(--border);
    }
    .muted { color: var(--muted); font-size: 0.85rem; }
    .match-true { color: var(--ok); font-weight: 700; }
    .match-false { color: var(--muted); }
    code { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.8rem; }
  </style>
</head>
<body>
  <div class="notice-bar" role="banner">Synthetic data - do not share publicly</div>
  <div class="container">
    <header class="top-header">
      <div>
        <h1>CRM Lifecycle Control Room</h1>
        <p class="muted" id="run-subtitle">Offline pipeline snapshot</p>
      </div>
      <div class="meta-pills" id="header-pills"></div>
    </header>

    <main>
      <section class="kpi-grid" aria-label="Summary metrics" id="kpi-grid"></section>

      <div class="grid-2">
        <section class="card" aria-label="Stage funnel">
          <h2>Lifecycle Stage Funnel</h2>
          <div id="stage-funnel"></div>
        </section>

        <section class="card" aria-label="Team by priority workload">
          <h2>Team &times; Priority Workload</h2>
          <div class="table-wrap">
            <table id="workload-table">
              <thead>
                <tr><th>Team</th><th class="num">P1</th><th class="num">P2</th><th class="num">P3</th><th class="num">P4</th><th class="num">Total</th></tr>
              </thead>
              <tbody></tbody>
            </table>
          </div>
        </section>
      </div>

      <div class="grid-2">
        <section class="card" aria-label="Rejects summary">
          <h2>Rejects by Reason Code</h2>
          <div class="table-wrap">
            <table id="rejects-table">
              <thead>
                <tr><th>Reason Code</th><th class="num">Count</th><th>Sample Row</th></tr>
              </thead>
              <tbody></tbody>
            </table>
          </div>
        </section>

        <section class="card" aria-label="Run health flags">
          <h2>Run Health Checks</h2>
          <div class="table-wrap">
            <table id="health-table">
              <thead>
                <tr><th>Metric</th><th class="num">Value</th><th class="num">Prev</th><th class="num">Drift</th><th>Flag</th></tr>
              </thead>
              <tbody></tbody>
            </table>
          </div>
        </section>
      </div>

      <section class="card" aria-label="Rule change impact">
        <h2>Rule-Change Impact Simulator</h2>
        <p class="muted" id="impact-summary"></p>
        <div class="table-wrap">
          <table id="impact-table">
            <thead>
              <tr><th>Lead ID</th><th>From Version</th><th>To Version</th><th>Old Stage</th><th>New Stage</th><th>Old Team</th><th>New Team</th></tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
      </section>

      <section class="card" aria-label="Threshold sensitivity sweep">
        <h2>Threshold Sensitivity Sweep</h2>
        <p class="muted" id="sensitivity-summary"></p>
        <div class="table-wrap">
          <table id="sensitivity-table">
            <thead>
              <tr><th>Parameter</th><th class="num">Threshold</th><th class="num">SQL</th><th class="num">MQL</th><th class="num">Subscriber</th><th class="num">Dormant</th></tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
      </section>

      <section class="card" aria-label="Team work queues and decision trace">
        <h2>Team Work Queues (Top 20) &amp; Lead Decision Trace</h2>
        <div class="controls">
          <label for="team-select">Team:</label>
          <select id="team-select"></select>
          <label for="lead-search">Search lead (ID, name, company):</label>
          <input type="search" id="lead-search" placeholder="e.g. L0139 or Apex" />
        </div>
        <div class="table-wrap">
          <table id="queue-table">
            <thead>
              <tr>
                <th class="num">Rank</th>
                <th>Lead</th>
                <th>Company</th>
                <th>Stage</th>
                <th>Priority</th>
                <th class="num">P-Score</th>
                <th class="num">Score</th>
                <th class="num">Trust</th>
                <th>Reason &amp; Why-Not</th>
                <th>Next Step</th>
                <th>Trace</th>
              </tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
        <div id="trace-panel" class="trace-box" hidden>
          <h3 id="trace-title" style="margin:0 0 0.4rem;font-size:1rem;"></h3>
          <p class="muted" id="trace-meta" style="margin:0 0 0.6rem;"></p>
          <div class="table-wrap">
            <table id="trace-table">
              <thead>
                <tr><th class="num">#</th><th>Rule ID</th><th>Matched</th><th>Facts Evaluated</th></tr>
              </thead>
              <tbody></tbody>
            </table>
          </div>
        </div>
      </section>
    </main>
  </div>

  <script id="crm-data" type="application/json">__CRM_DATA_JSON__</script>
  <script>
    (function () {
      const data = JSON.parse(document.getElementById("crm-data").textContent);

      function el(tag, text, className) {
        const node = document.createElement(tag);
        if (text !== undefined && text !== null) node.textContent = String(text);
        if (className) node.className = className;
        return node;
      }

      function clear(node) {
        while (node.firstChild) node.removeChild(node.firstChild);
      }

      // Header pills & subtitle
      document.getElementById("run-subtitle").textContent =
        "Run ID: " + data.meta.run_id + " | Status: " + data.meta.run_status;

      const pills = document.getElementById("header-pills");
      [
        ["as_of", data.meta.as_of_date],
        ["rules", data.meta.rules_version],
        ["raw_leads", data.meta.raw_leads],
        ["clean_leads", data.meta.clean_leads],
        ["rejects", data.meta.total_rejects],
      ].forEach(([k, v]) => {
        const span = el("span", null, "pill");
        span.appendChild(document.createTextNode(k + ": "));
        span.appendChild(el("strong", v));
        pills.appendChild(span);
      });

      // KPI cards
      const kpis = document.getElementById("kpi-grid");
      [
        ["Clean Leads Routed", data.meta.clean_leads],
        ["Duplicates Merged", data.meta.duplicates_merged],
        ["Total Rejects", data.meta.total_rejects],
        ["Avg Trust Score", data.meta.avg_trust_score],
        ["Teams Active", data.workload.length],
      ].forEach(([label, val]) => {
        const card = el("div", null, "card kpi-card");
        card.appendChild(el("div", label, "kpi-label"));
        card.appendChild(el("div", val, "kpi-value"));
        kpis.appendChild(card);
      });

      // Stage funnel
      const funnelEl = document.getElementById("stage-funnel");
      const maxStage = Math.max(1, ...data.stage_funnel.map((s) => s.count));
      data.stage_funnel.forEach((item) => {
        const row = el("div", null, "funnel-row");
        row.appendChild(el("div", item.stage));
        const track = el("div", null, "bar-track");
        const fill = el("div", null, "bar-fill");
        fill.style.width = ((item.count / maxStage) * 100).toFixed(1) + "%";
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el("div", item.count + " (" + item.pct + "%)", "num"));
        funnelEl.appendChild(row);
      });

      // Workload table
      const wlBody = document.querySelector("#workload-table tbody");
      data.workload.forEach((r) => {
        const tr = el("tr");
        tr.appendChild(el("td", r.team));
        tr.appendChild(el("td", r.P1, "num"));
        tr.appendChild(el("td", r.P2, "num"));
        tr.appendChild(el("td", r.P3, "num"));
        tr.appendChild(el("td", r.P4, "num"));
        tr.appendChild(el("td", r.total, "num"));
        wlBody.appendChild(tr);
      });

      // Rejects table
      const rejBody = document.querySelector("#rejects-table tbody");
      data.rejects_summary.forEach((r) => {
        const tr = el("tr");
        const tdCode = el("td");
        tdCode.appendChild(el("code", r.reason_code));
        tr.appendChild(tdCode);
        tr.appendChild(el("td", r.count, "num"));
        tr.appendChild(el("td", r.sample));
        rejBody.appendChild(tr);
      });

      // Run health table
      const healthBody = document.querySelector("#health-table tbody");
      data.run_health.forEach((h) => {
        const tr = el("tr");
        tr.appendChild(el("td", h.metric));
        tr.appendChild(el("td", h.value, "num"));
        tr.appendChild(el("td", h.previous_value === null ? "-" : h.previous_value, "num"));
        tr.appendChild(el("td", h.drift_pct === null ? "-" : h.drift_pct, "num"));
        const tdFlag = el("td");
        tdFlag.appendChild(el("span", h.flag, "badge badge-" + h.flag));
        tr.appendChild(tdFlag);
        healthBody.appendChild(tr);
      });

      // Rule-change impact
      const impSummary = document.getElementById("impact-summary");
      const impBody = document.querySelector("#impact-table tbody");
      if (data.rule_impact.length === 0) {
        impSummary.textContent = "No rule-change simulation rows recorded for this run.";
      } else {
        const counts = {};
        data.rule_impact.forEach((r) => {
          const k = r.old_stage + " -> " + r.new_stage;
          counts[k] = (counts[k] || 0) + 1;
        });
        impSummary.textContent =
          data.rule_impact.length + " leads changed: " +
          Object.entries(counts).map(([k, v]) => k + " (" + v + ")").join(", ");
        data.rule_impact.forEach((r) => {
          const tr = el("tr");
          tr.appendChild(el("td", r.lead_id));
          tr.appendChild(el("td", r.from_version));
          tr.appendChild(el("td", r.to_version));
          tr.appendChild(el("td", r.old_stage));
          tr.appendChild(el("td", r.new_stage));
          tr.appendChild(el("td", r.old_team));
          tr.appendChild(el("td", r.new_team));
          impBody.appendChild(tr);
        });
      }

      // Sensitivity sweep
      const sensSummary = document.getElementById("sensitivity-summary");
      const sensBody = document.querySelector("#sensitivity-table tbody");
      const sensRows = data.sensitivity || [];
      const fragRows = data.sensitivity_fragility || [];
      if (sensRows.length === 0) {
        sensSummary.textContent = "Run `python -m src.sensitivity` to populate threshold sweep rows.";
      } else {
        if (fragRows.length > 0) {
          const top = fragRows[0];
          sensSummary.textContent =
            "Most fragile interval: " + top.parameter + " " + top.from_value + " -> " + top.to_value +
            " (" + top.leads_moved + " leads moved, " + top.leads_per_unit + " leads/unit).";
        }
        sensRows.forEach((r) => {
          const tr = el("tr");
          tr.appendChild(el("td", r.parameter));
          tr.appendChild(el("td", r.value, "num"));
          tr.appendChild(el("td", r.SQL || 0, "num"));
          tr.appendChild(el("td", r.MQL || 0, "num"));
          tr.appendChild(el("td", r.Subscriber || 0, "num"));
          tr.appendChild(el("td", r.Dormant || 0, "num"));
          sensBody.appendChild(tr);
        });
      }

      // Team queue & trace inspector
      const teamSelect = document.getElementById("team-select");
      const searchInput = document.getElementById("lead-search");
      const queueBody = document.querySelector("#queue-table tbody");
      const tracePanel = document.getElementById("trace-panel");
      const traceTitle = document.getElementById("trace-title");
      const traceMeta = document.getElementById("trace-meta");
      const traceBody = document.querySelector("#trace-table tbody");

      const allOpt = el("option", "All Teams (" + data.leads.length + ")");
      allOpt.value = "__ALL__";
      teamSelect.appendChild(allOpt);
      data.teams.forEach((t) => {
        const opt = el("option", t);
        opt.value = t;
        teamSelect.appendChild(opt);
      });

      function showTrace(lead) {
        tracePanel.hidden = false;
        traceTitle.textContent =
          lead.lead_id + " - " + lead.name + " (" + lead.stage + " -> " + lead.team + ")";
        traceMeta.textContent =
          "Reason: " + lead.reason +
          " | Next step: " + (lead.next_step || "N/A") +
          " | Closest missed rule: " + (lead.why_not || "N/A") +
          " | Trust: " + lead.trust_score + "/100 (" + lead.trust_breakdown + ")";
        clear(traceBody);
        (data.traces[lead.lead_id] || []).forEach((t) => {
          const tr = el("tr");
          tr.appendChild(el("td", t.rule_order, "num"));
          const tdId = el("td");
          tdId.appendChild(el("code", t.rule_id));
          tr.appendChild(tdId);
          tr.appendChild(el("td", t.matched ? "MATCH" : "false", t.matched ? "match-true" : "match-false"));
          const tdFacts = el("td");
          tdFacts.appendChild(el("code", t.facts_json));
          tr.appendChild(tdFacts);
          traceBody.appendChild(tr);
        });
      }

      function renderQueue() {
        const teamFilter = teamSelect.value;
        const query = searchInput.value.trim().toLowerCase();
        let rows = data.leads.filter((l) => {
          const matchTeam = teamFilter === "__ALL__" || l.team === teamFilter;
          if (!matchTeam) return false;
          if (!query) return true;
          return (
            l.lead_id.toLowerCase().includes(query) ||
            l.name.toLowerCase().includes(query) ||
            l.company.toLowerCase().includes(query)
          );
        });
        rows.sort((a, b) => a.queue_rank - b.queue_rank || a.lead_id.localeCompare(b.lead_id));
        const topRows = rows.slice(0, 20);
        clear(queueBody);
        topRows.forEach((l) => {
          const tr = el("tr");
          tr.appendChild(el("td", l.queue_rank, "num"));
          tr.appendChild(el("td", l.lead_id + " - " + l.name));
          tr.appendChild(el("td", l.company));
          tr.appendChild(el("td", l.stage));
          const tdP = el("td");
          tdP.appendChild(el("span", l.priority, "badge badge-" + l.priority));
          tr.appendChild(tdP);
          tr.appendChild(el("td", l.priority_score, "num"));
          tr.appendChild(el("td", l.score, "num"));
          tr.appendChild(el("td", l.trust_score, "num"));
          const tdReason = el("td");
          tdReason.appendChild(el("div", l.reason));
          if (l.why_not) tdReason.appendChild(el("div", "Why not: " + l.why_not, "muted"));
          tr.appendChild(tdReason);
          tr.appendChild(el("td", l.next_step || ""));
          const tdBtn = el("td");
          const btn = el("button", "Inspect", "inspect-btn");
          btn.type = "button";
          btn.addEventListener("click", () => showTrace(l));
          tdBtn.appendChild(btn);
          tr.appendChild(tdBtn);
          queueBody.appendChild(tr);
        });
        if (query && topRows.length === 1) {
          showTrace(topRows[0]);
        }
      }

      teamSelect.addEventListener("change", renderQueue);
      searchInput.addEventListener("input", renderQueue);
      renderQueue();
    })();
  </script>
</body>
</html>
"""


def build_control_room_payload(
    con: duckdb.DuckDBPyConnection,
    as_of: date,
    rules_version: str,
    sensitivity_csv: Path | None = None,
) -> dict[str, Any]:
    """Read warehouse tables for as_of_date + rules_version into a JSON-safe payload."""
    run_rows = con.execute(
        "SELECT run_id, stage_name, rows_in, rows_out, rows_rejected, status FROM run_log WHERE as_of_date = ?",
        [as_of],
    ).fetchall()
    run_id = run_rows[0][0] if run_rows else f"run_{as_of.strftime('%Y%m%d')}_{rules_version}"
    run_status = "SUCCESS" if all(r[5] == "SUCCESS" for r in run_rows) and run_rows else "UNKNOWN"

    raw_leads_cnt = con.execute("SELECT COUNT(*) FROM stg_leads WHERE as_of_date = ?", [as_of]).fetchone()[0]
    clean_leads_cnt = con.execute("SELECT COUNT(*) FROM clean_leads WHERE as_of_date = ?", [as_of]).fetchone()[0]
    dups_merged = con.execute(
        "SELECT COUNT(*) FROM lead_id_map WHERE as_of_date = ? AND NOT is_survivor", [as_of]
    ).fetchone()[0]
    total_rejects = con.execute("SELECT COUNT(*) FROM rejects WHERE as_of_date = ?", [as_of]).fetchone()[0]
    avg_trust = con.execute(
        "SELECT COALESCE(ROUND(AVG(trust_score), 1), 100.0) FROM lead_lifecycle WHERE as_of_date = ? AND rules_version = ?",
        [as_of, rules_version],
    ).fetchone()[0]

    stage_rows = con.execute(
        """
        SELECT stage, COUNT(*) AS cnt
        FROM lead_lifecycle
        WHERE as_of_date = ? AND rules_version = ?
        GROUP BY stage
        ORDER BY cnt DESC, stage ASC
        """,
        [as_of, rules_version],
    ).fetchall()
    stage_funnel = [
        {
            "stage": st,
            "count": int(cnt),
            "pct": round(100.0 * cnt / clean_leads_cnt, 2) if clean_leads_cnt else 0.0,
        }
        for st, cnt in stage_rows
    ]

    wl_rows = con.execute(
        """
        SELECT team, priority, COUNT(*)
        FROM lead_lifecycle
        WHERE as_of_date = ? AND rules_version = ?
        GROUP BY team, priority
        ORDER BY team ASC, priority ASC
        """,
        [as_of, rules_version],
    ).fetchall()
    wl_map: dict[str, dict[str, Any]] = {}
    for tm, pr, cnt in wl_rows:
        entry = wl_map.setdefault(tm, {"team": tm, "P1": 0, "P2": 0, "P3": 0, "P4": 0, "total": 0})
        entry[pr] = int(cnt)
        entry["total"] += int(cnt)
    workload = [wl_map[k] for k in sorted(wl_map)]

    rej_rows = con.execute(
        """
        SELECT reason_code, COUNT(*) AS cnt, MIN(source_file || ' line ' || source_row_id || ': ' || reason_text) AS sample
        FROM rejects
        WHERE as_of_date = ?
        GROUP BY reason_code
        ORDER BY cnt DESC, reason_code ASC
        """,
        [as_of],
    ).fetchall()
    rejects_summary = [{"reason_code": rc, "count": int(cnt), "sample": smp} for rc, cnt, smp in rej_rows]

    health_rows = con.execute(
        """
        SELECT metric, value, previous_value, drift_pct, flag
        FROM run_health
        WHERE as_of_date = ?
        ORDER BY metric ASC
        """,
        [as_of],
    ).fetchall()
    run_health = [
        {
            "metric": m,
            "value": float(v),
            "previous_value": None if pv is None else float(pv),
            "drift_pct": None if dp is None else float(dp),
            "flag": fl,
        }
        for m, v, pv, dp, fl in health_rows
    ]

    impact_rows = con.execute(
        """
        SELECT lead_id, from_version, to_version, old_stage, new_stage, old_team, new_team
        FROM rule_change_impact
        WHERE as_of_date = ?
        ORDER BY lead_id ASC
        """,
        [as_of],
    ).fetchall()
    rule_impact = [
        {
            "lead_id": lid,
            "from_version": fv,
            "to_version": tv,
            "old_stage": os,
            "new_stage": ns,
            "old_team": ot,
            "new_team": nt,
        }
        for lid, fv, tv, os, ns, ot, nt in impact_rows
    ]

    lead_rows = con.execute(
        """
        SELECT
            ll.lead_id,
            TRIM(COALESCE(cl.first_name, '') || ' ' || COALESCE(cl.last_name, '')) AS name,
            COALESCE(cl.company, '') AS company,
            ll.stage,
            ll.team,
            ll.priority,
            ll.priority_score,
            ll.queue_rank,
            ll.score,
            ll.trust_score,
            cl.trust_breakdown,
            ll.reason,
            COALESCE(ll.why_not, '') AS why_not,
            COALESCE(ll.next_step, '') AS next_step
        FROM lead_lifecycle ll
        INNER JOIN clean_leads cl
          ON ll.lead_id = cl.lead_id AND ll.as_of_date = cl.as_of_date
        WHERE ll.as_of_date = ? AND ll.rules_version = ?
        ORDER BY ll.team ASC, ll.queue_rank ASC, ll.lead_id ASC
        """,
        [as_of, rules_version],
    ).fetchall()
    leads = [
        {
            "lead_id": r[0],
            "name": r[1],
            "company": r[2],
            "stage": r[3],
            "team": r[4],
            "priority": r[5],
            "priority_score": float(r[6]),
            "queue_rank": int(r[7]),
            "score": int(r[8]),
            "trust_score": int(r[9]),
            "trust_breakdown": r[10],
            "reason": r[11],
            "why_not": r[12],
            "next_step": r[13],
        }
        for r in lead_rows
    ]
    teams = sorted({l["team"] for l in leads})

    trace_rows = con.execute(
        """
        SELECT lead_id, rule_order, rule_id, matched, facts_json
        FROM lead_decision_trace
        WHERE as_of_date = ? AND rules_version = ?
        ORDER BY lead_id ASC, rule_order ASC
        """,
        [as_of, rules_version],
    ).fetchall()
    traces: dict[str, list[dict[str, Any]]] = {}
    for lid, ro, rid, m, fj in trace_rows:
        traces.setdefault(lid, []).append(
            {"rule_order": int(ro), "rule_id": rid, "matched": bool(m), "facts_json": fj}
        )

    sensitivity_rows: list[dict[str, Any]] = []
    fragility_rows: list[dict[str, Any]] = []
    if sensitivity_csv is not None and sensitivity_csv.exists():
        s_df = pd.read_csv(sensitivity_csv)
        if not s_df.empty:
            fragility_rows = compute_fragility_summary(s_df)
            piv = s_df.pivot_table(index=["parameter", "value"], columns="stage", values="lead_count", fill_value=0).reset_index()
            for _, r in piv.sort_values(["parameter", "value"]).iterrows():
                sensitivity_rows.append(
                    {
                        "parameter": str(r["parameter"]),
                        "value": int(r["value"]),
                        "SQL": int(r.get("SQL", 0)),
                        "MQL": int(r.get("MQL", 0)),
                        "Subscriber": int(r.get("Subscriber", 0)),
                        "Dormant": int(r.get("Dormant", 0)),
                    }
                )

    return {
        "meta": {
            "as_of_date": as_of.isoformat(),
            "rules_version": rules_version,
            "run_id": run_id,
            "run_status": run_status,
            "raw_leads": int(raw_leads_cnt),
            "clean_leads": int(clean_leads_cnt),
            "duplicates_merged": int(dups_merged),
            "total_rejects": int(total_rejects),
            "avg_trust_score": float(avg_trust),
        },
        "stage_funnel": stage_funnel,
        "workload": workload,
        "rejects_summary": rejects_summary,
        "run_health": run_health,
        "rule_impact": rule_impact,
        "sensitivity": sensitivity_rows,
        "sensitivity_fragility": fragility_rows,
        "teams": teams,
        "leads": leads,
        "traces": traces,
    }


def render_control_room_html(payload: dict[str, Any]) -> str:
    """Embed JSON safely (escaping </ to prevent closing <script>) into offline HTML."""
    raw_json = json.dumps(payload, ensure_ascii=False)
    safe_json = raw_json.replace("</", "<\\/")
    return HTML_TEMPLATE.replace("__CRM_DATA_JSON__", safe_json)


def generate_control_room(
    *,
    db_path: Path,
    out_path: Path,
    as_of: date,
    rules_version: str,
) -> Path:
    """Read DuckDB warehouse and write output/control_room.html."""
    if not db_path.exists():
        raise FileNotFoundError(f"DuckDB warehouse not found: {db_path}")
    sens_csv = out_path.parent / "sensitivity.csv"
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        payload = build_control_room_payload(con, as_of, rules_version, sensitivity_csv=sens_csv)
    finally:
        con.close()

    html_str = render_control_room_html(payload)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(html_str)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate offline Control Room HTML dashboard.")
    parser.add_argument("--as-of", default="2026-11-16", help="Reference date YYYY-MM-DD.")
    parser.add_argument("--rules-version", default="v1.0", help="Rules version to render.")
    parser.add_argument("--db", default="output/crm.duckdb", help="DuckDB file path.")
    parser.add_argument("--out", default="output/control_room.html", help="Output HTML file path.")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    db_path = Path(args.db) if Path(args.db).is_absolute() else root / args.db
    out_path = Path(args.out) if Path(args.out).is_absolute() else root / args.out

    written = generate_control_room(
        db_path=db_path,
        out_path=out_path,
        as_of=date.fromisoformat(args.as_of),
        rules_version=args.rules_version,
    )
    print(f"Generated offline Control Room -> {written}")


if __name__ == "__main__":
    main()

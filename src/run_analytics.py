"""Execute Part C analytics SQL against DuckDB and write sql/analytics_results.md."""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd


def split_sql_queries(sql_text: str) -> list[dict[str, str]]:
    """Split sql/analytics.sql into titled query blocks without breaking on ';' inside comments."""
    chunks: list[list[str]] = []
    current: list[str] = []
    for line in sql_text.splitlines():
        current.append(line)
        stripped = line.strip()
        if stripped and not stripped.startswith("--") and stripped.endswith(";"):
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)

    queries: list[dict[str, str]] = []
    for lines in chunks:
        comments = [ln for ln in lines if ln.strip().startswith("--")]
        sql_lines = [ln for ln in lines if not ln.strip().startswith("--")]
        sql_body = "\n".join(sql_lines).strip().rstrip(";").strip()
        if not sql_body:
            continue
        title = next(
            (ln.lstrip("- ").strip() for ln in comments if re.match(r"^--\s*Q\d+:", ln)),
            f"Query {len(queries) + 1}",
        )
        queries.append(
            {
                "title": title,
                "comments": "\n".join(comments),
                "sql": sql_body,
            }
        )
    return queries


def df_to_markdown(df: pd.DataFrame) -> str:
    """Format a DataFrame as a clean GitHub-flavored Markdown table."""
    if df.empty:
        return "_(0 rows returned)_"
    headers = [str(c) for c in df.columns]
    sep = ["---" for _ in headers]
    rows = ["| " + " | ".join(headers) + " |", "| " + " | ".join(sep) + " |"]
    for _, row in df.iterrows():
        cells = ["" if pd.isna(v) else str(v) for v in row.tolist()]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def run_analytics(db_path: Path, sql_path: Path, out_path: Path) -> list[dict[str, Any]]:
    """Run all queries in sql_path against db_path and write markdown results."""
    if not db_path.exists():
        raise FileNotFoundError(f"DuckDB warehouse not found: {db_path}")
    sql_text = sql_path.read_text(encoding="utf-8")
    queries = split_sql_queries(sql_text)

    con = duckdb.connect(str(db_path), read_only=True)
    results: list[dict[str, Any]] = []
    md_lines = [
        "# Part C Analytics Results",
        "",
        f"Generated from `{db_path.name}` running `{sql_path.parent.name}/{sql_path.name}`.",
        "",
    ]
    try:
        for q in queries:
            df = con.execute(q["sql"]).df()
            results.append({"title": q["title"], "df": df})
            md_lines.append(f"## {q['title']}")
            md_lines.append("")
            if q["comments"]:
                md_lines.append("```sql")
                md_lines.append(q["comments"])
                md_lines.append("```")
                md_lines.append("")
            md_lines.append(df_to_markdown(df))
            md_lines.append("")
    finally:
        con.close()

    with out_path.open("w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md_lines))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Part C analytics SQL against DuckDB.")
    parser.add_argument("--db", default="output/crm.duckdb", help="DuckDB file path.")
    parser.add_argument("--sql", default="sql/analytics.sql", help="Analytics SQL file.")
    parser.add_argument("--out", default="sql/analytics_results.md", help="Markdown results output path.")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    db_path = Path(args.db) if Path(args.db).is_absolute() else root / args.db
    sql_path = Path(args.sql) if Path(args.sql).is_absolute() else root / args.sql
    out_path = Path(args.out) if Path(args.out).is_absolute() else root / args.out

    results = run_analytics(db_path, sql_path, out_path)
    print(f"Executed {len(results)} analytics queries -> {out_path}")


if __name__ == "__main__":
    main()

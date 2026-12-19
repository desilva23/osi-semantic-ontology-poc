"""Baseline for comparison: plain text-to-SQL over the raw tables, with no semantic layer.

This is how many "chat with your data" bots work. It sees only table and column
names, so it has to guess what "revenue" means, which currency the amounts are in,
and which orders and customers should count.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

import duckdb
import pandas as pd

from .llm import get_client, model_name

_SQL_BLOCK = re.compile(r"```(?:sql)?\s*(.*?)```", re.S | re.I)


@dataclass
class NaiveResult:
    answer: str
    sql: str | None = None
    data: pd.DataFrame | None = None
    error: str | None = None


def raw_schema(conn: duckdb.DuckDBPyConnection) -> str:
    rows = conn.execute("""
        SELECT table_name, column_name, data_type FROM information_schema.columns
        WHERE table_schema = 'main' ORDER BY table_name, ordinal_position""").fetchall()
    tables: dict[str, list[str]] = {}
    for table, column, dtype in rows:
        tables.setdefault(table, []).append(f"{column} {dtype}")
    return "\n".join(f"{t}({', '.join(cols)})" for t, cols in tables.items())


def _extract_sql(text: str) -> str:
    match = _SQL_BLOCK.search(text)
    sql = (match.group(1) if match else text).strip().rstrip(";").strip()
    if ";" in sql:
        raise ValueError("Only a single statement is allowed")
    if not re.match(r"^(select|with)\b", sql, re.I):
        raise ValueError("Only SELECT queries are allowed")
    return sql


def ask_naive(question: str, conn: duckdb.DuckDBPyConnection, today: date | None = None) -> NaiveResult:
    client = get_client()
    today = today or date.today()
    prompt = f"""You are a text-to-SQL assistant for a DuckDB database. Today is {today.isoformat()}.
Tables:
{raw_schema(conn)}

Write ONE DuckDB SELECT query that answers the question. Return only the SQL in a ```sql block.

Question: {question}"""
    try:
        response = client.chat.completions.create(
            model=model_name(), temperature=0.1, messages=[{"role": "user", "content": prompt}])
        sql = _extract_sql(response.choices[0].message.content or "")
    except ValueError as exc:
        return NaiveResult(answer="", error=f"Could not get a usable query: {exc}")
    try:
        # The connection is read-only, and results are capped.
        df = conn.execute(f"SELECT * FROM ({sql}) AS q LIMIT 1000").df()
    except duckdb.Error as exc:
        return NaiveResult(answer="", sql=sql, error=f"Query failed: {exc}")

    summary = client.chat.completions.create(
        model=model_name(), temperature=0.1, messages=[{"role": "user", "content":
            f"Question: {question}\nSQL result (first rows):\n{df.head(30).to_string(index=False)}\n\n"
            "Answer the question in 2-3 sentences using these numbers."}])
    return NaiveResult(answer=(summary.choices[0].message.content or "").strip(), sql=sql, data=df)


# The four traps built into the data, and how to tell from SQL whether a query handled each.
TRAPS = [
    ("currency", "Converts the four currencies to USD", r"usd_rate|fx_rates"),
    ("status", "Leaves out returned and cancelled orders", r"status\s*(=|<>|!=|in\b|not\s+in)|'completed'"),
    ("discount", "Subtracts discounts", r"discount"),
    ("test_accounts", "Leaves out QA test accounts", r"is_test"),
]


def trap_check(sql: str | None) -> list[dict]:
    """Which data traps a query handles, judged from its SQL text (a heuristic, shown as such)."""
    text = (sql or "").lower()
    return [{"id": tid, "label": label, "handled": bool(re.search(pattern, text))}
            for tid, label, pattern in TRAPS]

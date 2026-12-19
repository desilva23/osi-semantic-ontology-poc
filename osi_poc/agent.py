"""Governed analytics agent: a Groq LLM that can only answer through the OSI semantic layer.

The model never sees raw tables or writes SQL. It looks up business vocabulary in
the ontology, reads metric definitions, and asks the compiler for numbers. Every
figure it reports therefore uses the governed definition.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

import duckdb
import pandas as pd
from rdflib import Graph

from .compiler import GRAINS, OPERATORS, Compiler, Query, QueryError, execute
from .llm import get_client, model_name
from .model import SemanticModel
from .ontology import metric_exclusions, search_glossary

MAX_STEPS = 8
MAX_ROWS_TO_LLM = 60

TOOLS = [
    {"type": "function", "function": {
        "name": "search_glossary",
        "description": "Resolve a business term or synonym (e.g. 'revenue', 'AOV', 'geography') to the "
                       "governed metrics, fields and datasets in the semantic ontology. Call this first "
                       "for every business term in the question.",
        "parameters": {"type": "object", "properties": {
            "term": {"type": "string", "description": "A business word or phrase from the question"}},
            "required": ["term"]}}},
    {"type": "function", "function": {
        "name": "list_metrics",
        "description": "List every governed metric with its description and synonyms.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "list_dimensions",
        "description": "List the fields you can group or filter by, as dataset.field.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "describe_metric",
        "description": "Get a metric's full definition: description, SQL expression and what it excludes.",
        "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "query_metrics",
        "description": "Compute governed metrics, optionally grouped by dimensions and filtered. "
                       "Dates filter the order date (inclusive).",
        "parameters": {"type": "object", "properties": {
            "metrics": {"type": "array", "items": {"type": "string"}, "description": "Metric names"},
            "dimensions": {"type": "array", "items": {"type": "string"},
                           "description": "Group-by fields as dataset.field, e.g. customers.region"},
            "filters": {"type": "array", "items": {"type": "object", "properties": {
                "field": {"type": "string", "description": "dataset.field"},
                "op": {"type": "string", "enum": list(OPERATORS)},
                "value": {"description": "A value, or a list of values for in / not in"}},
                "required": ["field", "op", "value"]}},
            "time_grain": {"type": "string", "enum": list(GRAINS),
                           "description": "Bucket time dimensions (e.g. orders.order_date) by this grain"},
            "start_date": {"type": "string", "description": "YYYY-MM-DD, inclusive"},
            "end_date": {"type": "string", "description": "YYYY-MM-DD, inclusive"},
            "order_by": {"type": "string", "description": "A metric name to sort by (descending)"},
            "limit": {"type": "integer"}},
            "required": ["metrics"]}}},
]


@dataclass
class Step:
    tool: str
    arguments: dict
    result: dict
    sql: str | None = None


@dataclass
class AgentResult:
    answer: str
    steps: list[Step] = field(default_factory=list)
    data: pd.DataFrame | None = None
    error: str | None = None


def system_prompt(model: SemanticModel, today: date) -> str:
    return f"""You are a governed analytics assistant for a retailer. Today is {today.isoformat()}.

You answer ONLY with numbers returned by the query_metrics tool. You never invent figures, never
write SQL and never assume a definition: business definitions live in the OSI semantic model.

Model guidance: {model.instructions}

How to work:
1. For each business term in the question, call search_glossary to find the governed metric or field.
2. If the meaning matters to the answer, call describe_metric.
3. Call query_metrics. Translate relative dates ("last quarter", "this year") into explicit
   start_date/end_date using today's date. Quarters are calendar quarters.
4. Answer concisely: lead with the number(s), state units (USD) and the date range, and add one
   line saying which governed definition you used and what it excludes. Format money with
   thousands separators and 2 decimals, rates as percentages. Use a small markdown table for
   breakdowns.
If the question cannot be answered with the governed metrics, say so and list what is available."""


class GovernedAgent:
    def __init__(self, model: SemanticModel, compiler: Compiler, graph: Graph,
                 conn: duckdb.DuckDBPyConnection, today: date | None = None):
        self.model, self.compiler, self.graph, self.conn = model, compiler, graph, conn
        self.today = today or date.today()

    # -------------------------------------------------------------- tools
    def _tool(self, name: str, args: dict) -> tuple[dict, str | None, pd.DataFrame | None]:
        if name == "search_glossary":
            return {"matches": search_glossary(self.graph, str(args.get("term", "")))}, None, None
        if name == "list_metrics":
            return {"metrics": [{"name": m.name, "label": m.display_name, "description": m.description,
                                 "synonyms": m.synonyms} for m in self.model.metrics.values()]}, None, None
        if name == "list_dimensions":
            return {"dimensions": [{"name": f.qualified, "datatype": f.datatype, "is_time": f.is_time,
                                    "description": f.description} for f in self.model.dimensions()]}, None, None
        if name == "describe_metric":
            m = self.model.metrics.get(str(args.get("name", "")).lower())
            if m is None:
                return {"error": f"Unknown metric. Valid: {list(self.model.metrics)}"}, None, None
            return {"name": m.name, "label": m.display_name, "description": m.description,
                    "expression": m.sql, "desired_direction": m.direction,
                    "excludes": metric_exclusions(self.graph, m.name)}, None, None
        if name == "query_metrics":
            q = Query(metrics=list(args.get("metrics") or []),
                      dimensions=list(args.get("dimensions") or []),
                      filters=list(args.get("filters") or []),
                      time_grain=args.get("time_grain") or None,
                      start_date=args.get("start_date") or None,
                      end_date=args.get("end_date") or None,
                      order_by=args.get("order_by") or None,
                      limit=int(args.get("limit") or 200))
            compiled = self.compiler.compile(q)
            df = execute(self.conn, compiled)
            rows = json.loads(df.head(MAX_ROWS_TO_LLM).to_json(orient="records", date_format="iso"))
            return {"row_count": len(df), "rows": rows,
                    "truncated": len(df) > MAX_ROWS_TO_LLM}, compiled.sql, df
        return {"error": f"Unknown tool {name}"}, None, None

    # --------------------------------------------------------------- loop
    def iter_ask(self, question: str, history: list[dict] | None = None, client=None):
        """Run the agent, yielding events as they happen, so a UI can show each step live:
        {"type": "thinking"} before each model call, {"type": "step", "step": Step} after each
        tool call, then {"type": "done", "result": AgentResult}."""
        client = client or get_client()
        messages = [{"role": "system", "content": system_prompt(self.model, self.today)}]
        messages += history or []
        messages.append({"role": "user", "content": question})
        result = AgentResult(answer="")

        for _ in range(MAX_STEPS):
            yield {"type": "thinking"}
            response = client.chat.completions.create(
                model=model_name(), messages=messages, tools=TOOLS, tool_choice="auto", temperature=0.1)
            msg = response.choices[0].message
            if not msg.tool_calls:
                result.answer = (msg.content or "").strip()
                yield {"type": "done", "result": result}
                return
            messages.append({"role": "assistant", "content": msg.content or "", "tool_calls": [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in msg.tool_calls]})
            for tc in msg.tool_calls:
                args: dict = {}
                try:
                    args = json.loads(tc.function.arguments or "{}")
                    payload, sql, df = self._tool(tc.function.name, args)
                except (QueryError, json.JSONDecodeError, ValueError, TypeError) as exc:
                    payload, sql, df = {"error": str(exc)}, None, None
                except duckdb.Error as exc:
                    payload, sql, df = {"error": f"Database error: {exc}"}, None, None
                if df is not None:
                    result.data = df
                step = Step(tc.function.name, args, payload, sql)
                result.steps.append(step)
                yield {"type": "step", "step": step}
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": json.dumps(payload, default=str)})
        result.error = f"Stopped after {MAX_STEPS} steps without a final answer."
        result.answer = result.error
        yield {"type": "done", "result": result}

    def ask(self, question: str, history: list[dict] | None = None, client=None) -> AgentResult:
        for event in self.iter_ask(question, history, client):
            if event["type"] == "done":
                return event["result"]
        raise RuntimeError("agent ended without a result")  # unreachable

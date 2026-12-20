"""HTTP API for the Next.js UI: a thin FastAPI layer over the tested osi_poc package.

Vercel runs this file as a Python function; every /api/* request is routed here
(vercel.json). Locally:  uv run uvicorn api.index:app --reload --port 8000
"""

from __future__ import annotations

import json
import math
import os
import sys
import threading
from datetime import date
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if os.getenv("VERCEL") and not os.getenv("OSI_DB_PATH"):
    os.environ["OSI_DB_PATH"] = "/tmp/retail.duckdb"  # the deployment's file system is read-only

import duckdb  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from osi_poc import DB_PATH, MODEL_PATH  # noqa: E402
from osi_poc.agent import GovernedAgent  # noqa: E402
from osi_poc.compiler import GRAINS, Compiler, Query, QueryError, execute  # noqa: E402
from osi_poc.conversion_map import build as build_conversion  # noqa: E402
from osi_poc.interchange import compare, compilers, load_all, local_replica  # noqa: E402
from osi_poc.llm import is_configured, model_name  # noqa: E402
from osi_poc.model import SemanticModel  # noqa: E402
from osi_poc.naive import ask_naive, trap_check  # noqa: E402
from osi_poc.ontology import (SAMPLE_QUERIES, build_graph, metric_exclusions, run_sparql,  # noqa: E402
                              search_glossary)
from osi_poc.validate import validate  # noqa: E402
from osi_poc.yaml_spans import dump_with_spans  # noqa: E402

app = FastAPI(title="OSI Semantic Ontology POC API")
_lock = threading.Lock()
Q3 = ("2026-07-01", "2026-09-30")


# ------------------------------------------------------------------ resources
@lru_cache(maxsize=1)
def _conn() -> duckdb.DuckDBPyConnection:
    with _lock:
        if not DB_PATH.exists():
            import runpy
            runpy.run_path(str(ROOT / "data" / "generate_data.py"))["main"](DB_PATH)
        return duckdb.connect(str(DB_PATH), read_only=True)


def cursor() -> duckdb.DuckDBPyConnection:
    return _conn().cursor()


@lru_cache(maxsize=1)
def _model():
    model = SemanticModel.load(MODEL_PATH)
    return model, Compiler(model), build_graph(model)


@lru_cache(maxsize=1)
def _interchange():
    return load_all()


def _records(df: pd.DataFrame) -> list[dict]:
    out = json.loads(df.to_json(orient="records", date_format="iso", double_precision=10))
    for row in out:
        for k, v in row.items():
            if isinstance(v, str) and len(v) >= 19 and v[10:19] == "T00:00:00":
                row[k] = v[:10]
            elif isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                row[k] = None
    return out


# ------------------------------------------------------------------ overview
@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/status")
def status():
    return {"llm": {"configured": is_configured(), "model": model_name()}}


@app.get("/api/overview")
def overview():
    model, compiler, graph = _model()
    raw = cursor().execute("SELECT SUM(gross_amount) FROM orders WHERE order_date BETWEEN ? AND ?",
                           list(Q3)).fetchone()[0]
    gov = execute(cursor(), compiler.compile(Query(metrics=["net_revenue"], start_date=Q3[0], end_date=Q3[1])))
    governed = float(gov["net_revenue"][0])
    trend = execute(cursor(), compiler.compile(Query(metrics=["net_revenue"], dimensions=["orders.order_date"],
                                                     time_grain="quarter")))
    evidence = json.loads((ROOT / "semantic" / "dbt_metricflow_verification.json").read_text())
    values = [c for chk in evidence["checks"] for c in chk["comparisons"]]
    ix = _interchange()
    hand, conv = compilers(ix["osi_from_snowflake"])
    names = [m["name"] for m in ix["hand_osi"]["metrics"]]
    sf_match = compare(cursor(), hand, conv, names, start_date=Q3[0], end_date=Q3[1])
    return {
        "model": {"name": model.name, "version": model.version, "datasets": len(model.datasets),
                  "metrics": len(model.metrics), "triples": len(graph)},
        "q3": {"label": "Q3 2026", "start": Q3[0], "end": Q3[1], "raw_sum": float(raw),
               "governed": governed, "overstatement": float(raw) / governed},
        "trend": _records(trend),
        "traps": [
            {"id": "currency", "label": "Four currencies", "detail": "USD, EUR, GBP and INR mixed in one column"},
            {"id": "status", "label": "Returns and cancellations", "detail": "About one order in five is not revenue"},
            {"id": "discount", "label": "Discounts", "detail": "Gross amount is before discounts"},
            {"id": "test_accounts", "label": "QA test accounts", "detail": "12 fake accounts placing huge orders"},
        ],
        "proof": {
            "snowflake_osi": {"matching": int(sf_match["match"].sum()), "total": len(sf_match),
                              "round_trip_differences": len(ix["round_trip_diff"])},
            "dbt": {"matching": sum(c["match"] for c in values), "total": len(values),
                    "dbt_version": evidence["versions"]["dbt"], "metricflow_version": evidence["versions"]["metricflow"],
                    "checked": evidence["generated_at"][:10]},
        },
        "llm": {"configured": is_configured(), "model": model_name()},
    }


# ------------------------------------------------------------------ model
@app.get("/api/model")
def model_view():
    model, _, graph = _model()
    raw = yaml.safe_load(MODEL_PATH.read_text())
    issues = validate(raw, cursor())
    text, spans = dump_with_spans(raw)
    keyed = {f"{path[-2].rstrip('s')}:{path[-1]}": span for path, span in spans.items() if len(path) == 2}
    return {
        "name": model.name, "version": model.version, "description": model.description,
        "instructions": model.instructions, "yaml": text, "spans": keyed,
        "validation": {"errors": sum(i.level == "error" for i in issues),
                       "issues": [{"level": i.level, "path": i.path, "message": i.message} for i in issues]},
        "datasets": [{"name": d.name, "source": d.source, "description": d.description,
                      "primary_key": d.primary_key, "synonyms": d.synonyms,
                      "fields": [{"name": f.name, "qualified": f.qualified, "datatype": f.datatype,
                                  "is_time": f.is_time, "hidden": f.hidden, "expression": f.sql,
                                  "description": f.description, "synonyms": f.synonyms}
                                 for f in d.fields.values()]} for d in model.datasets.values()],
        "relationships": [{"name": r.name, "from": r.from_ds, "to": r.to_ds, "cardinality": r.cardinality,
                           "on": [f"{r.from_ds}.{a} = {r.to_ds}.{b}" for a, b in zip(r.from_columns, r.to_columns)]}
                          for r in model.relationships],
        "metrics": [{"name": m.name, "label": m.display_name, "description": m.description,
                     "expression": m.sql, "synonyms": m.synonyms, "direction": m.direction,
                     "datatype": m.datatype, "datasets": sorted({d for d, _ in m.refs}),
                     "refs": [f"{d}.{f}" for d, f in m.refs],
                     "excludes": [e["class"] for e in metric_exclusions(graph, m.name)]}
                    for m in model.metrics.values()],
    }


# ------------------------------------------------------------------ ontology
@app.get("/api/ontology")
def ontology():
    model, _, graph = _model()
    ext = model.extension("ONTOLOGY_POC")
    concepts = ext.get("concepts", {})
    nodes, edges = [], []
    for ds in model.datasets.values():
        nodes.append({"id": f"c:{ds.name}", "kind": "concept", "label": concepts.get(ds.name, ds.name),
                      "dataset": ds.name, "description": ds.description, "synonyms": ds.synonyms,
                      "fields": [f.name for f in ds.fields.values() if not f.hidden]})
    for r in model.relationships:
        edges.append({"id": f"r:{r.name}", "source": f"c:{r.from_ds}", "target": f"c:{r.to_ds}",
                      "kind": "relationship", "label": r.name, "cardinality": r.cardinality})
    reverse = {v: k for k, v in concepts.items()}
    for sub in ext.get("subclasses", []):
        nodes.append({"id": f"s:{sub['class']}", "kind": "subclass", "label": sub["class"], "rule": sub["rule"],
                      "parent": sub["parent"]})
        edges.append({"id": f"sub:{sub['class']}", "source": f"s:{sub['class']}",
                      "target": f"c:{reverse.get(sub['parent'], sub['parent'])}", "kind": "subClassOf",
                      "label": "subClassOf"})
    for m in model.metrics.values():
        nodes.append({"id": f"m:{m.name}", "kind": "metric", "label": m.display_name, "metric": m.name,
                      "description": m.description, "synonyms": m.synonyms, "expression": m.sql})
        for ds in sorted({d for d, _ in m.refs}):
            edges.append({"id": f"d:{m.name}:{ds}", "source": f"m:{m.name}", "target": f"c:{ds}",
                          "kind": "dependsOn", "label": "dependsOn"})
        for cls in ext.get("metric_exclusions", {}).get(m.name, []):
            edges.append({"id": f"x:{m.name}:{cls}", "source": f"m:{m.name}", "target": f"s:{cls}",
                          "kind": "excludes", "label": "excludes"})
    return {"nodes": nodes, "edges": edges, "triples": len(graph),
            "sample_queries": [{"label": k, "query": v.strip()} for k, v in SAMPLE_QUERIES.items()],
            "turtle_size": len(graph.serialize(format="turtle"))}


@app.get("/api/ontology/turtle")
def turtle():
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(_model()[2].serialize(format="turtle"), media_type="text/turtle")


@app.get("/api/glossary")
def glossary(term: str):
    return {"term": term, "matches": search_glossary(_model()[2], term)}


class SparqlIn(BaseModel):
    query: str = Field(max_length=5000)


@app.post("/api/sparql")
def sparql(body: SparqlIn):
    if any(w in body.query.upper() for w in ("INSERT", "DELETE", "LOAD", "CLEAR", "DROP", "CREATE")):
        raise HTTPException(400, "Only SELECT / ASK queries are allowed")
    try:
        return {"rows": run_sparql(_model()[2], body.query)}
    except Exception as exc:  # noqa: BLE001 - parse errors go back to the editor
        raise HTTPException(400, f"SPARQL error: {exc}") from exc


# ------------------------------------------------------------------ query
class QueryIn(BaseModel):
    metrics: list[str]
    dimensions: list[str] = []
    filters: list[dict] = []
    time_grain: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    order_by: str | None = None
    limit: int = 500


@app.post("/api/query")
def query(body: QueryIn):
    _, compiler, _ = _model()
    try:
        compiled = compiler.compile(Query(**body.model_dump()))
        df = execute(cursor(), compiled)
    except QueryError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"sql": compiled.sql, "params": [str(p) for p in compiled.params],
            "columns": compiled.columns, "rows": _records(df)}


@app.get("/api/catalog")
def catalog():
    model, _, _ = _model()
    return {"metrics": [{"name": m.name, "label": m.display_name, "description": m.description}
                        for m in model.metrics.values()],
            "dimensions": [{"name": f.qualified, "label": f.name.replace("_", " "), "datatype": f.datatype,
                            "is_time": f.is_time, "description": f.description} for f in model.dimensions()],
            "grains": list(GRAINS)}


# ------------------------------------------------------------------ AI
class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    history: list[dict] = []


def _llm_guard():
    if not is_configured():
        raise HTTPException(503, "GROQ_API_KEY is not set on the server")


def _step_json(step) -> dict:
    return {"tool": step.tool, "arguments": step.arguments, "sql": step.sql,
            "result": json.loads(json.dumps(step.result, default=str))}


@app.post("/api/agent")
def agent(body: AskIn):
    """Streams NDJSON events: thinking, step (one per tool call), done (answer + rows), error."""
    _llm_guard()
    model, compiler, graph = _model()
    history = [h for h in body.history if h.get("role") in ("user", "assistant")][-6:]

    def events():
        try:
            gov = GovernedAgent(model, compiler, graph, cursor(), today=date.today())
            for ev in gov.iter_ask(body.question, history=history):
                if ev["type"] == "thinking":
                    yield json.dumps({"type": "thinking"}) + "\n"
                elif ev["type"] == "step":
                    yield json.dumps({"type": "step", "step": _step_json(ev["step"])}) + "\n"
                else:
                    res = ev["result"]
                    rows = _records(res.data) if res.data is not None else []
                    yield json.dumps({"type": "done", "answer": res.answer, "error": res.error,
                                      "rows": rows[:200]}) + "\n"
        except Exception as exc:  # noqa: BLE001 - report API failures to the chat
            yield json.dumps({"type": "error", "message": str(exc)}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")


@app.post("/api/naive")
def naive(body: AskIn):
    _llm_guard()
    try:
        res = ask_naive(body.question, cursor(), today=date.today())
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"LLM call failed: {exc}") from exc
    return {"answer": res.answer, "sql": res.sql, "error": res.error,
            "rows": _records(res.data.head(50)) if res.data is not None else [],
            "traps": trap_check(res.sql)}


# ------------------------------------------------------------------ interchange
@app.get("/api/interchange")
def interchange():
    ix = _interchange()
    def dump(doc):  # compact YAML, the same writer the conversion sheet uses
        return dump_with_spans(doc)[0]

    return {
        "snowflake_yaml": dump(ix["snowflake"]), "osi_yaml": dump(ix["osi_from_snowflake"]),
        "import_notes": ix["import_notes"], "round_trip_diff": ix["round_trip_diff"],
        "round_trip_yaml": dump(ix["round_trip"]),
        "export_yaml": dump(ix["snowflake_from_hand"]), "export_notes": ix["hand_export_notes"],
        "converted_valid": not any(i.level == "error" for i in validate(ix["osi_from_snowflake"], cursor(),
                                                                         local_replica)),
        "tables": len(ix["snowflake"]["tables"]), "datasets": len(ix["osi_from_snowflake"]["datasets"]),
    }


class CompareIn(BaseModel):
    dimension: str | None = None
    start_date: str | None = Q3[0]
    end_date: str | None = Q3[1]


@app.post("/api/interchange/compare")
def interchange_compare(body: CompareIn):
    ix = _interchange()
    hand, conv = compilers(ix["osi_from_snowflake"])
    names = [m["name"] for m in ix["hand_osi"]["metrics"]]
    try:
        df = compare(cursor(), hand, conv, names, [body.dimension] if body.dimension else [],
                     body.start_date, body.end_date)
    except QueryError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"rows": _records(df), "all_match": bool(df["match"].all())}


@app.get("/api/conversion")
def conversion():
    data = build_conversion()
    data["evidence"] = json.loads((ROOT / "semantic" / "dbt_metricflow_verification.json").read_text())
    return data

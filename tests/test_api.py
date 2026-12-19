"""API tests: every endpoint the Next.js UI calls, without a Groq key."""

import json

import pytest
from fastapi.testclient import TestClient

from api.index import app
from osi_poc.agent import GovernedAgent

client = TestClient(app)


def test_overview_numbers():
    d = client.get("/api/overview").json()
    assert d["q3"]["governed"] == pytest.approx(521030.03962)
    assert d["q3"]["overstatement"] > 100
    assert d["proof"]["snowflake_osi"] == {"matching": 7, "total": 7, "round_trip_differences": 0}
    assert d["proof"]["dbt"]["matching"] == d["proof"]["dbt"]["total"] == 112
    assert len(d["trend"]) == 8


def test_model_is_valid():
    d = client.get("/api/model").json()
    assert d["validation"]["errors"] == 0
    assert {m["name"] for m in d["metrics"]} >= {"net_revenue", "return_rate"}
    rev = next(m for m in d["metrics"] if m["name"] == "net_revenue")
    assert set(rev["excludes"]) == {"TestCustomer", "ReturnedOrder", "CancelledOrder"}


def test_ontology_graph_is_connected():
    d = client.get("/api/ontology").json()
    ids = {n["id"] for n in d["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in d["edges"])
    assert {e["kind"] for e in d["edges"]} == {"relationship", "subClassOf", "dependsOn", "excludes"}


def test_glossary_and_sparql():
    assert client.get("/api/glossary", params={"term": "GMV"}).json()["matches"][0]["name"] == "gross_bookings"
    q = client.get("/api/ontology").json()["sample_queries"][0]["query"]
    assert client.post("/api/sparql", json={"query": q}).json()["rows"]
    assert client.post("/api/sparql", json={"query": "DELETE WHERE { ?s ?p ?o }"}).status_code == 400


def test_query_and_errors():
    d = client.post("/api/query", json={"metrics": ["net_revenue"], "dimensions": ["customers.region"],
                                        "start_date": "2026-07-01", "end_date": "2026-09-30"}).json()
    assert sum(r["net_revenue"] for r in d["rows"]) == pytest.approx(521030.03962)
    assert "ds_orders" in d["sql"]
    assert client.post("/api/query", json={"metrics": ["profit"]}).status_code == 400
    quarterly = client.post("/api/query", json={"metrics": ["order_count"], "dimensions": ["orders.order_date"],
                                                "time_grain": "quarter"}).json()
    assert quarterly["rows"][0]["order_date_quarter"] == "2025-01-01"


def test_interchange_and_conversion():
    ix = client.get("/api/interchange").json()
    assert ix["converted_valid"] and ix["round_trip_diff"] == []
    cmp = client.post("/api/interchange/compare", json={"dimension": "customers.region"}).json()
    assert cmp["all_match"] and len(cmp["rows"]) == 21
    conv = client.get("/api/conversion").json()
    assert len(conv["concepts"]) == 10
    assert all(c["highlights"][pane] for c in conv["concepts"] for pane in ("snowflake", "osi", "dbt"))
    assert conv["evidence"]["all_match"] is True


def test_ai_endpoints_need_a_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert client.post("/api/agent", json={"question": "revenue?"}).status_code == 503
    assert client.post("/api/naive", json={"question": "revenue?"}).status_code == 503


def test_agent_streams_steps(monkeypatch):
    """The agent endpoint streams one event per step, using the scripted fake client."""
    from tests.test_agent import FakeClient, _call

    fake = FakeClient([([_call(1, "search_glossary", {"term": "revenue"})], None),
                       ([_call(2, "query_metrics", {"metrics": ["net_revenue"]})], None),
                       (None, "Net revenue is $X.")])
    monkeypatch.setenv("GROQ_API_KEY", "test")
    original = GovernedAgent.iter_ask
    monkeypatch.setattr(GovernedAgent, "iter_ask",
                        lambda self, q, history=None, client=None: original(self, q, history, fake))
    lines = client.post("/api/agent", json={"question": "revenue?"}).text.strip().split("\n")
    events = [json.loads(line) for line in lines]
    assert [e["type"] for e in events] == ["thinking", "step", "thinking", "step", "thinking", "done"]
    assert events[-1]["answer"] == "Net revenue is $X." and events[-1]["rows"]


def test_parallel_requests_do_not_crash_the_graph():
    """rdflib's SPARQL parser is not thread-safe; the API must serialize graph queries."""
    import concurrent.futures as cf

    with cf.ThreadPoolExecutor(8) as ex:
        codes = list(ex.map(lambda _: client.get("/api/model").status_code, range(12)))
        codes += list(ex.map(lambda t: client.get("/api/glossary", params={"term": t}).status_code,
                             ["sales", "AOV", "GMV", "region"] * 3))
    assert set(codes) == {200}

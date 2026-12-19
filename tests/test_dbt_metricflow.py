"""OSI -> dbt MetricFlow converter tests (no dbt install needed).

The end-to-end proof with the real dbt + MetricFlow is scripts/verify_dbt_metricflow.py; these
tests make sure its saved evidence and generated project are still current."""

import json

import duckdb
import pytest
import yaml

from osi_poc import DB_PATH, MODEL_PATH, ROOT
from osi_poc.compiler import Compiler, Query, execute
from osi_poc.dbt_metricflow import _agg_spans, _rewrite_refs, osi_to_dbt
from osi_poc.interchange import load_all
from osi_poc.model import SemanticModel

EVIDENCE = ROOT / "semantic" / "dbt_metricflow_verification.json"
GENERATED = ROOT / "generated" / "dbt_metricflow_project"


@pytest.fixture(scope="module")
def project():
    return osi_to_dbt(load_all()["osi_from_snowflake"])


def _semantic(project):
    return yaml.safe_load(project.files["models/marts/_semantic_models.yml"])["models"]


def test_agg_spans():
    sql = "1.0 * COUNT(DISTINCT CASE WHEN s = 'x(' THEN id END) / NULLIF(SUM(a * b), 0)"
    spans = _agg_spans(sql)
    assert [(s[2], s[3]) for s in spans] == [
        ("count_distinct", "CASE WHEN s = 'x(' THEN id END"), ("sum", "a * b")]


def test_rewrite_refs_flattens_joined_columns():
    joined = []
    out = _rewrite_refs("SUM(CASE WHEN NOT customers.is_test THEN orders.amt * fx_rates.rate END)", "orders", joined)
    assert out == "SUM(CASE WHEN NOT customers_is_test THEN amt * fx_rates_rate END)"
    assert joined == [("customers", "is_test"), ("fx_rates", "rate")]


def test_every_metric_is_converted(project):
    osi_metrics = {m["name"] for m in load_all()["osi_from_snowflake"]["metrics"]}
    assert set(project.metrics) == osi_metrics


def test_metric_types(project):
    assert project.metrics["net_revenue"]["type"] == "simple"
    assert project.metrics["order_count"]["agg"] == "count_distinct"
    assert project.metrics["average_order_value"] == {
        "dbt_metric": "average_order_value", "type": "ratio", "inputs": ["net_revenue", "order_count"]}
    assert project.metrics["return_rate"]["type"] == "ratio"


def test_enriched_model_joins_only_needed_columns(project):
    sql = project.files["models/marts/orders_enriched.sql"]
    assert "customers.is_test as customers_is_test" in sql
    assert "fx_rates.usd_rate as fx_rates_usd_rate" in sql
    assert "products" not in sql
    orders = next(m for m in _semantic(project) if m["semantic_model"]["name"] == "orders")
    assert orders["name"] == "orders_enriched"
    assert orders["agg_time_dimension"] == "order_date"


def test_entities_follow_relationships(project):
    orders = next(m for m in _semantic(project) if m["semantic_model"]["name"] == "orders")
    entities = {c["name"]: c["entity"] for c in orders["columns"] if "entity" in c}
    assert entities["order_id"] == {"type": "primary", "name": "orders"}
    assert entities["customer_id"] == {"type": "foreign", "name": "customers"}
    assert entities["currency"] == {"type": "foreign", "name": "fx_rates"}


def test_enriched_model_sql_matches_osi(conn_db, project):
    """Run the generated SQL on DuckDB and recompute net revenue from it by hand."""
    stg = {name.split("/")[-1][:-4]: sql for name, sql in project.files.items()
           if name.startswith("models/staging/") and name.endswith(".sql")}
    for name, sql in stg.items():
        table = name.removeprefix("stg_")
        sql = sql.replace(f"{{{{ source('raw', '{table}') }}}}", f"main.{table}")
        conn_db.execute(f"CREATE OR REPLACE TEMP VIEW {name} AS {sql}")
    enriched = project.files["models/marts/orders_enriched.sql"]
    for name in stg:
        enriched = enriched.replace(f"{{{{ ref('{name}') }}}}", name)
    conn_db.execute(f"CREATE OR REPLACE TEMP VIEW orders_enriched AS {enriched}")
    revenue = conn_db.execute("""SELECT SUM(CASE WHEN NOT customers_is_test THEN recognized_amount * fx_rates_usd_rate
        ELSE 0 END) FROM orders_enriched""").fetchone()[0]
    expected = execute(conn_db, Compiler(SemanticModel.load(MODEL_PATH)).compile(Query(metrics=["net_revenue"])))
    assert float(revenue) == pytest.approx(float(expected["net_revenue"][0]))


@pytest.fixture(scope="module")
def conn_db():
    if not DB_PATH.exists():
        pytest.skip("run `uv run python data/generate_data.py` first")
    c = duckdb.connect(str(DB_PATH), read_only=True)
    yield c
    c.close()


def test_saved_evidence_is_current(conn_db):
    """The saved MetricFlow evidence must still agree with today's OSI numbers."""
    evidence = json.loads(EVIDENCE.read_text())
    assert evidence["all_match"] is True
    total = next(c for c in evidence["checks"] if c["check"] == "Q3 2026 total")
    osi = execute(conn_db, Compiler(SemanticModel.load(MODEL_PATH)).compile(
        Query(metrics=["net_revenue"], start_date="2026-07-01", end_date="2026-09-30")))
    mf_value = next(c["metricflow"] for c in total["comparisons"] if c["metric"] == "net_revenue")
    assert mf_value == pytest.approx(float(osi["net_revenue"][0]))


def test_committed_project_is_current(project):
    """generated/dbt_metricflow_project must equal what the converter produces now."""
    for rel, content in project.files.items():
        assert (GENERATED / rel).read_text() == content, f"{rel} is stale: rerun scripts/verify_dbt_metricflow.py"

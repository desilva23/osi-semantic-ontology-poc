"""Tests: the OSI model is valid, compiled SQL matches hand-written ground truth,
and the ontology resolves business vocabulary to the right metrics."""

import duckdb
import pytest
import yaml

from osi_poc import DB_PATH, MODEL_PATH
from osi_poc.compiler import Compiler, Query, QueryError, execute
from osi_poc.model import SemanticModel
from osi_poc.ontology import build_graph, metric_exclusions, search_glossary
from osi_poc.validate import validate

Q3_2026 = ("2026-07-01", "2026-09-30")


@pytest.fixture(scope="module")
def conn():
    if not DB_PATH.exists():
        pytest.skip("run `uv run python data/generate_data.py` first")
    c = duckdb.connect(str(DB_PATH), read_only=True)
    yield c
    c.close()


@pytest.fixture(scope="module")
def model():
    return SemanticModel.load(MODEL_PATH)


@pytest.fixture(scope="module")
def compiler(model):
    return Compiler(model)


def test_model_is_valid(conn):
    raw = yaml.safe_load(MODEL_PATH.read_text())
    errors = [i for i in validate(raw, conn) if i.level == "error"]
    assert errors == []


def test_validator_catches_broken_reference(conn):
    raw = yaml.safe_load(MODEL_PATH.read_text())
    raw["metrics"][0]["expression"]["sql"] = "SUM(orders.no_such_column)"
    assert any("does not resolve" in i.message for i in validate(raw, conn))


def test_net_revenue_matches_ground_truth(conn, compiler):
    truth = conn.execute("""
        SELECT c.region, SUM((o.gross_amount - o.discount_amount) * f.usd_rate)
        FROM orders o JOIN customers c USING (customer_id) JOIN fx_rates f USING (currency)
        WHERE o.status = 'completed' AND NOT c.is_test AND o.order_date BETWEEN ? AND ?
        GROUP BY 1 ORDER BY 1""", list(Q3_2026)).fetchall()
    df = execute(conn, compiler.compile(Query(
        metrics=["net_revenue"], dimensions=["customers.region"],
        start_date=Q3_2026[0], end_date=Q3_2026[1])))
    assert list(df["region"]) == [r for r, _ in truth]
    assert list(df["net_revenue"]) == pytest.approx([float(v) for _, v in truth])


def test_base_dataset_is_fact_table(compiler):
    sql = compiler.compile(Query(metrics=["net_revenue"])).sql
    assert 'FROM "ds_orders" AS orders' in sql


def test_return_rate_and_filters(conn, compiler):
    truth = conn.execute("""
        SELECT 1.0 * COUNT(*) FILTER (WHERE o.status = 'returned')
               / COUNT(*) FILTER (WHERE o.status IN ('completed', 'returned'))
        FROM orders o JOIN customers c USING (customer_id)
        WHERE NOT c.is_test AND o.channel = 'web'""").fetchone()[0]
    df = execute(conn, compiler.compile(Query(
        metrics=["return_rate"], filters=[{"field": "orders.channel", "op": "=", "value": "web"}])))
    assert df["return_rate"][0] == pytest.approx(float(truth))


def test_time_grain(conn, compiler):
    df = execute(conn, compiler.compile(Query(
        metrics=["order_count"], dimensions=["orders.order_date"], time_grain="quarter")))
    assert list(df.columns) == ["order_date_quarter", "order_count"]
    assert len(df) == 8


def test_rejects_unknown_names(compiler):
    with pytest.raises(QueryError):
        compiler.compile(Query(metrics=["revenue; DROP TABLE orders"]))
    with pytest.raises(QueryError):
        compiler.compile(Query(metrics=["net_revenue"], dimensions=["orders.secret"]))
    with pytest.raises(QueryError):
        compiler.compile(Query(metrics=["net_revenue"],
                               filters=[{"field": "orders.channel", "op": "; --", "value": "x"}]))


def test_filter_values_are_parameters(compiler):
    compiled = compiler.compile(Query(
        metrics=["net_revenue"], filters=[{"field": "customers.region", "op": "=", "value": "x' OR 1=1 --"}]))
    assert "OR 1=1" not in compiled.sql
    assert "x' OR 1=1 --" in compiled.params


@pytest.mark.parametrize("term, expected", [
    ("revenue", "net_revenue"), ("AOV", "average_order_value"), ("GMV", "gross_bookings"),
    ("geography", "customers.region"), ("refund rate", "return_rate")])
def test_glossary_resolves_synonyms(model, term, expected):
    hits = search_glossary(build_graph(model), term)
    assert hits and hits[0]["name"] == expected


def test_ontology_exclusions(model):
    excluded = {e["class"] for e in metric_exclusions(build_graph(model), "net_revenue")}
    assert excluded == {"TestCustomer", "ReturnedOrder", "CancelledOrder"}

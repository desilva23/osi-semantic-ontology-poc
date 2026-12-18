"""Snowflake semantic view <-> OSI interchange: conversions are valid, lossless and give
the same numbers as the hand-written OSI model."""

import duckdb
import pytest
import yaml

from osi_poc import DB_PATH, MODEL_PATH
from osi_poc.compiler import Compiler
from osi_poc.interchange import SNOWFLAKE_VIEW_PATH, compare, compilers, local_replica
from osi_poc.model import SemanticModel
from osi_poc.snowflake import (_inline, osi_to_snowflake, sf_type_to_osi, snowflake_to_osi,
                               structural_diff)
from osi_poc.validate import validate

ALL_METRICS = ["net_revenue", "gross_bookings", "order_count", "active_customers",
               "average_order_value", "return_rate", "units_sold"]


@pytest.fixture(scope="module")
def conn():
    if not DB_PATH.exists():
        pytest.skip("run `uv run python data/generate_data.py` first")
    c = duckdb.connect(str(DB_PATH), read_only=True)
    yield c
    c.close()


@pytest.fixture(scope="module")
def sv():
    return yaml.safe_load(SNOWFLAKE_VIEW_PATH.read_text())


@pytest.fixture(scope="module")
def osi_from_sf(sv):
    return snowflake_to_osi(sv)[0]


def test_converted_osi_is_valid(conn, osi_from_sf):
    errors = [i for i in validate(osi_from_sf, conn, local_replica) if i.level == "error"]
    assert errors == []


def test_round_trip_is_lossless(sv, osi_from_sf):
    assert structural_diff(sv, osi_to_snowflake(osi_from_sf)[0]) == []


@pytest.mark.parametrize("dims", [[], ["customers.region"], ["products.category", "orders.channel"]])
def test_same_numbers_as_hand_written_osi(conn, osi_from_sf, dims):
    hand, converted = compilers(osi_from_sf)
    df = compare(conn, hand, converted, ALL_METRICS, dims, "2026-01-01", "2026-12-31")
    assert df["match"].all(), df[~df["match"]]


def test_hand_written_osi_survives_export_and_reimport(conn):
    """OSI -> Snowflake -> OSI must still compute the same numbers."""
    hand_raw = yaml.safe_load(MODEL_PATH.read_text())
    sv, notes = osi_to_snowflake(hand_raw)
    back = snowflake_to_osi(sv)[0]
    df = compare(conn, Compiler(SemanticModel.from_dict(hand_raw)),
                 Compiler(SemanticModel.from_dict(back), local_replica), ALL_METRICS)
    assert df["match"].all()
    assert any("ONTOLOGY_POC" in n for n in notes)  # the lossy parts are reported, not hidden


def test_derived_metrics_are_inlined(osi_from_sf):
    aov = next(m for m in osi_from_sf["metrics"] if m["name"] == "average_order_value")
    assert "orders.net_revenue" not in aov["expression"]["sql"]
    assert "SUM(CASE WHEN NOT customers.is_test" in aov["expression"]["sql"]
    assert aov["nonportable_extensions"][0]["data"]["expr"].startswith("orders.net_revenue")


def test_inline_leaves_string_literals_alone():
    out = _inline("COUNT(CASE WHEN note = 'orders.total' THEN 1 END) + orders.total",
                  {"orders.total": "SUM(orders.amount)"}, {})
    assert out == "COUNT(CASE WHEN note = 'orders.total' THEN 1 END) + (SUM(orders.amount))"


def test_private_snowflake_items_become_hidden(osi_from_sf):
    orders = next(d for d in osi_from_sf["datasets"] if d["name"] == "orders")
    gross = next(f for f in orders["fields"] if f["name"] == "gross_amount")
    assert gross["extended_metadata"]["hidden"] is True
    returned = next(m for m in osi_from_sf["metrics"] if m["name"] == "returned_orders")
    assert returned["extended_metadata"]["hidden"] is True


@pytest.mark.parametrize("sf, osi", [("NUMBER(38,0)", "Integer"), ("NUMBER(14,2)", "Decimal"),
                                     ("NUMBER", "Integer"), ("VARCHAR(255)", "String"),
                                     ("TIMESTAMP_NTZ", "DateTime"), ("TIMESTAMP_TZ", "DateTimeTz"),
                                     ("FLOAT", "Float"), ("VARIANT", "Opaque")])
def test_type_mapping(sf, osi):
    assert sf_type_to_osi(sf) == osi

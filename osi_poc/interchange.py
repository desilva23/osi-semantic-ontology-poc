"""Interchange checks: do two semantic models give the same numbers?"""

from __future__ import annotations

import duckdb
import pandas as pd
import yaml

from . import MODEL_PATH, ROOT
from .compiler import Compiler, Query, execute
from .model import SemanticModel
from .snowflake import osi_to_snowflake, snowflake_to_osi, structural_diff

SNOWFLAKE_VIEW_PATH = ROOT / "semantic" / "retail_snowflake_semantic_view.yaml"


def local_replica(source: str) -> str:
    """Map a Snowflake table (RETAIL_DB.PUBLIC.ORDERS) to its local DuckDB copy (main.orders)."""
    return "main." + str(source).split(".")[-1].lower()


def dump(doc: dict) -> str:
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100)


def load_all():
    """Load the Snowflake view and run every conversion the Interchange tab shows."""
    sv = yaml.safe_load(SNOWFLAKE_VIEW_PATH.read_text())
    osi_from_sf, import_notes = snowflake_to_osi(sv)
    sv_round_trip, export_notes = osi_to_snowflake(osi_from_sf)
    hand_osi = yaml.safe_load(MODEL_PATH.read_text())
    sv_from_hand, hand_export_notes = osi_to_snowflake(hand_osi)
    return {
        "snowflake": sv, "osi_from_snowflake": osi_from_sf, "import_notes": import_notes,
        "round_trip": sv_round_trip, "round_trip_notes": export_notes,
        "round_trip_diff": structural_diff(sv, sv_round_trip),
        "hand_osi": hand_osi, "snowflake_from_hand": sv_from_hand, "hand_export_notes": hand_export_notes,
    }


def compare(conn: duckdb.DuckDBPyConnection, left: Compiler, right: Compiler, metrics: list[str],
            dimensions: list[str] | None = None, start_date: str | None = None,
            end_date: str | None = None, tolerance: float = 1e-6) -> pd.DataFrame:
    """Run each metric through both compilers and line the results up."""
    dimensions = dimensions or []
    rows = []
    for metric in metrics:
        q = Query(metrics=[metric], dimensions=dimensions, start_date=start_date, end_date=end_date)
        a = execute(conn, left.compile(q)).rename(columns={metric: "hand_written_osi"})
        b = execute(conn, right.compile(q)).rename(columns={metric: "converted_from_snowflake"})
        keys = [c for c in a.columns if c != "hand_written_osi"]
        merged = a.merge(b, on=keys, how="outer") if keys else pd.concat([a, b], axis=1)
        merged.insert(0, "metric", metric)
        rows.append(merged)
    out = pd.concat(rows, ignore_index=True)
    l, r = out["hand_written_osi"].astype(float), out["converted_from_snowflake"].astype(float)
    out["difference"] = (l - r).abs()
    out["match"] = out["difference"] <= tolerance * l.abs().clip(lower=1)
    return out


def compilers(osi_from_snowflake: dict) -> tuple[Compiler, Compiler]:
    hand = Compiler(SemanticModel.load(MODEL_PATH))
    converted = Compiler(SemanticModel.from_dict(osi_from_snowflake), local_replica)
    return hand, converted

"""Where each business concept lives in the Snowflake, OSI and dbt versions of the model.

Feeds the three-pane conversion view: pick a concept and it is highlighted in all three
formats at once, with a plain-English note on what changed between them.
"""

from __future__ import annotations

import yaml

from .dbt_metricflow import osi_to_dbt
from .interchange import load_all
from .yaml_spans import dump_with_spans

SEM = "models/marts/_semantic_models.yml"
MET = "models/marts/_metrics.yml"
ENR = "models/marts/orders_enriched.sql"

CONCEPTS = [
    {"id": "customers", "ref": "D-01", "kind": "Table", "label": "customers",
     "sf": [("tables", "customers")], "osi": [("datasets", "customers")],
     "dbt": [("models/staging/stg_customers.sql", None), (SEM, ("models", "stg_customers"))],
     "change": "Snowflake's base_table (database, schema, table) becomes a one-line OSI source. dbt "
               "turns it into a staging model (stg_customers.sql) plus a semantic model."},
    {"id": "orders", "ref": "D-02", "kind": "Table", "label": "orders",
     "sf": [("tables", "orders")], "osi": [("datasets", "orders")],
     "dbt": [(ENR, None), (SEM, ("models", "orders_enriched"))],
     "change": "In dbt the orders semantic model sits on a generated orders_enriched model, because "
               "its metrics also need columns from customers and fx_rates."},
    {"id": "region", "ref": "F-01", "kind": "Column", "label": "customers.region",
     "sf": [("tables", "customers", "dimensions", "region")],
     "osi": [("datasets", "customers", "fields", "region")],
     "dbt": [(SEM, ("models", "stg_customers", "columns", "region"))],
     "change": "A Snowflake dimension of type VARCHAR becomes an OSI field of type String, then a dbt "
               "categorical dimension. Sample values ride in OSI's SNOWFLAKE extension."},
    {"id": "order_date", "ref": "F-02", "kind": "Column", "label": "orders.order_date",
     "sf": [("tables", "orders", "time_dimensions", "order_date")],
     "osi": [("datasets", "orders", "fields", "order_date")],
     "dbt": [(SEM, ("models", "orders_enriched", "columns", "order_date"))],
     "change": "A Snowflake time_dimension becomes an OSI field with is_time: true, then a dbt time "
               "dimension at day granularity that MetricFlow uses as metric_time."},
    {"id": "is_test", "ref": "F-03", "kind": "Column", "label": "customers.is_test",
     "sf": [("tables", "customers", "dimensions", "is_test")],
     "osi": [("datasets", "customers", "fields", "is_test")],
     "dbt": [(ENR, "customers_is_test")],
     "change": "The test-account flag lives on customers. dbt metrics can't reach across tables, so "
               "the converter copies it onto orders_enriched as customers_is_test."},
    {"id": "order_placed_by", "ref": "R-01", "kind": "Relationship", "label": "orders → customers",
     "sf": [("relationships", "order_placed_by")], "osi": [("relationships", "order_placed_by")],
     "dbt": [(SEM, ("models", "orders_enriched", "columns", "customer_id")), (ENR, "as customers on")],
     "change": "Snowflake's left_table / right_table becomes OSI's from / to (many-to-one). dbt has no "
               "relationship list: it marks customer_id as a foreign entity, and the enriched model joins."},
    {"id": "net_revenue", "ref": "M-01", "kind": "Metric", "label": "net_revenue",
     "sf": [("tables", "orders", "metrics", "net_revenue")], "osi": [("metrics", "net_revenue")],
     "dbt": [(SEM, ("models", "orders_enriched", "metrics", "net_revenue"))],
     "change": "A Snowflake table metric is lifted to a model-level OSI metric. In dbt it becomes a "
               "simple metric (agg: sum) whose formula reads the enriched columns."},
    {"id": "order_count", "ref": "M-02", "kind": "Metric", "label": "order_count",
     "sf": [("tables", "orders", "metrics", "order_count")], "osi": [("metrics", "order_count")],
     "dbt": [(SEM, ("models", "orders_enriched", "metrics", "order_count"))],
     "change": "COUNT(DISTINCT …) in the formula becomes dbt's agg: count_distinct, with the inside "
               "of the count as the expression."},
    {"id": "average_order_value", "ref": "M-03", "kind": "Metric", "label": "average_order_value",
     "sf": [("metrics", "average_order_value")], "osi": [("metrics", "average_order_value")],
     "dbt": [(MET, ("metrics", "average_order_value"))],
     "change": "Snowflake writes revenue ÷ orders by name. OSI can't refer to other metrics, so the "
               "converter writes both formulas out in full. dbt turns it back into a ratio metric."},
    {"id": "return_rate", "ref": "M-04", "kind": "Metric", "label": "return_rate",
     "sf": [("metrics", "return_rate"), ("tables", "orders", "metrics", "returned_orders"),
            ("tables", "orders", "metrics", "fulfilled_orders")],
     "osi": [("metrics", "return_rate")],
     "dbt": [(MET, ("metrics", "return_rate")), (SEM, ("models", "orders_enriched", "metrics", "returned_orders")),
             (SEM, ("models", "orders_enriched", "metrics", "fulfilled_orders"))],
     "change": "Built from two private Snowflake metrics. OSI inlines them and marks them hidden; dbt "
               "rebuilds a ratio over the two hidden simple metrics."},
]


def _line_span(text: str, needle: str) -> tuple[int, int] | None:
    for i, line in enumerate(text.split("\n"), 1):
        if needle in line:
            return (i, i)
    return None


def build() -> dict:
    ix = load_all()
    sf_text, sf_spans = dump_with_spans(ix["snowflake"])
    osi_text, osi_spans = dump_with_spans(ix["osi_from_snowflake"])
    project = osi_to_dbt(ix["osi_from_snowflake"])

    dbt_files: dict[str, str] = {}
    dbt_spans: dict[str, dict] = {}
    order = [SEM, MET, ENR] + sorted(f for f in project.files if f.startswith("models/staging/") and f.endswith(".sql"))
    for path in order + sorted(f for f in project.files if f not in order):
        content = project.files[path]
        if path.endswith(".yml"):
            content, spans = dump_with_spans(yaml.safe_load(content))
            dbt_spans[path] = spans
        dbt_files[path] = content

    def lookup(spans: dict, names: tuple) -> tuple[int, int] | None:
        return spans.get(tuple(names))

    concepts = []
    for c in CONCEPTS:
        hl = {"snowflake": [], "osi": [], "dbt": []}
        for names in c["sf"]:
            if span := lookup(sf_spans, names):
                hl["snowflake"].append({"file": "retail_snowflake_semantic_view.yaml", "start": span[0], "end": span[1]})
        for names in c["osi"]:
            if span := lookup(osi_spans, names):
                hl["osi"].append({"file": "retail_from_snowflake.osi.yaml", "start": span[0], "end": span[1]})
        for path, target in c["dbt"]:
            text = dbt_files[path]
            if target is None:
                span = (1, len(text.rstrip("\n").split("\n")))
            elif isinstance(target, str):
                span = _line_span(text, target)
            else:
                span = lookup(dbt_spans.get(path, {}), target)
            if span:
                hl["dbt"].append({"file": path, "start": span[0], "end": span[1]})
        concepts.append({k: c[k] for k in ("id", "ref", "kind", "label", "change")} | {"highlights": hl})

    return {
        "panes": {
            "snowflake": {"title": "Snowflake semantic view", "files": [
                {"path": "retail_snowflake_semantic_view.yaml", "language": "yaml", "text": sf_text}]},
            "osi": {"title": "OSI model", "files": [
                {"path": "retail_from_snowflake.osi.yaml", "language": "yaml", "text": osi_text}]},
            "dbt": {"title": "dbt MetricFlow project", "files": [
                {"path": p, "language": "sql" if p.endswith(".sql") else "yaml", "text": t}
                for p, t in dbt_files.items()]},
        },
        "concepts": concepts,
        "notes": {"snowflake_to_osi": ix["import_notes"], "osi_to_dbt": project.notes},
        "metrics": project.metrics,
    }


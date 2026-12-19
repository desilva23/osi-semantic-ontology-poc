"""Convert an OSI semantic model into a dbt project with a MetricFlow semantic layer.

Targets the dbt 1.12 "latest" semantic layer spec (semantic models nested under `models:`,
simple metrics with `agg:`), verified with dbt-core 1.12.8 + dbt-metricflow 0.16.0.

The hard part: in MetricFlow a simple metric aggregates columns of ONE semantic model, but
OSI metrics can span datasets, e.g. SUM(orders.amount * fx_rates.usd_rate) with a filter
on customers.is_test. The official Ossie dbt converter drops such metrics. This converter
does what dbt teams do by hand instead:

1. one staging model per OSI dataset (`stg_<dataset>`), selecting the OSI field expressions;
2. for each fact dataset whose metrics touch other datasets, an enriched model
   (`<dataset>_enriched`) that joins in exactly the columns those metrics need, following
   the OSI relationships (many-to-one only, so rows never fan out);
3. a semantic model per dataset, with entities from primary keys and relationships, and
   dimensions from the OSI fields;
4. metrics: an OSI metric that is one aggregate becomes a simple metric; one that combines
   aggregates becomes a ratio metric (a / NULLIF(b, 0)) or a derived metric, built from
   simple metrics (reusing an existing one when the aggregate is identical).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import yaml

from .compiler import Compiler, QueryError
from .model import SemanticModel

_AGG_RE = re.compile(r"\b(SUM|COUNT|AVG|MIN|MAX|MEDIAN)\s*\(", re.I)
_REF_RE = re.compile(r"\b([A-Za-z_]\w*)\.([A-Za-z_]\w*)\b")
_STRING_RE = re.compile(r"'(?:[^']|'')*'")
_AGG_NAMES = {"sum": "sum", "avg": "average", "min": "min", "max": "max", "median": "median"}
_RATIO_RE = re.compile(r"^(?:1(?:\.0*)?\s*\*\s*)?@0@\s*/\s*(?:NULLIF\(\s*@1@\s*,\s*0\s*\)|@1@)$", re.I)


@dataclass
class DbtProject:
    files: dict[str, str]
    notes: list[str] = field(default_factory=list)
    metrics: dict[str, dict] = field(default_factory=dict)   # OSI metric -> {dbt name, type, ...}
    dimensions: dict[str, str] = field(default_factory=dict)  # "customers.region" -> "customers__region"


def _mask_literals(sql: str) -> str:
    """Same-length copy of sql with string literal contents blanked, so indexes still line up."""
    return _STRING_RE.sub(lambda m: "'" + "_" * (len(m.group(0)) - 2) + "'", sql)


def _agg_spans(sql: str) -> list[tuple[int, int, str, str]]:
    """Top-level aggregate calls in sql as (start, end, agg, inner expression)."""
    masked, spans, pos = _mask_literals(sql), [], 0
    for m in _AGG_RE.finditer(masked):
        if m.start() < pos:
            continue
        depth, open_at = 0, m.end() - 1
        for j in range(open_at, len(masked)):
            depth += {"(": 1, ")": -1}.get(masked[j], 0)
            if depth == 0:
                break
        else:
            raise ValueError(f"Unbalanced parentheses in: {sql}")
        func, inner = m.group(1).lower(), sql[open_at + 1:j].strip()
        if func == "count":
            if inner.upper().startswith("DISTINCT "):
                agg, inner = "count_distinct", inner[9:].strip()
            else:
                agg, inner = "count", ("1" if inner == "*" else inner)
        else:
            agg = _AGG_NAMES[func]
        spans.append((m.start(), j + 1, agg, inner))
        pos = j + 1
    return spans


def _rewrite_refs(sql: str, base: str, joined: list[tuple[str, str]]) -> str:
    """base.field -> field ; other.field -> other_field (a column of the enriched model)."""
    masked, out, last = _mask_literals(sql), [], 0
    for m in _REF_RE.finditer(masked):
        ds, fld = m.group(1).lower(), m.group(2).lower()
        out.append(sql[last:m.start()])
        if ds == base:
            out.append(fld)
        else:
            out.append(f"{ds}_{fld}")
            if (ds, fld) not in joined:
                joined.append((ds, fld))
        last = m.end()
    out.append(sql[last:])
    return "".join(out)


def _norm(sql: str) -> str:
    return " ".join(sql.split()).lower()


def _dump(doc: dict) -> str:
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100)


def osi_to_dbt(osi: dict, project_name: str = "retail_semantic_layer",
               source_database: str = "RETAIL_DB", source_schema: str = "PUBLIC") -> DbtProject:
    model = SemanticModel.from_dict(osi)
    compiler = Compiler(model)
    notes: list[str] = []
    files: dict[str, str] = {}

    # ------------------------------------------------------------ plan metrics
    plans = []
    enriched: dict[str, dict[str, tuple[str, str]]] = {}
    for m in model.metrics.values():
        try:
            base = compiler._base_dataset([m])
        except QueryError as exc:
            notes.append(f"metric {m.name}: dropped, {exc}")
            continue
        joined: list[tuple[str, str]] = []
        sql = _rewrite_refs(m.sql, base, joined)
        spans = _agg_spans(sql)
        if not spans:
            notes.append(f"metric {m.name}: dropped, no aggregate found in '{m.sql}'")
            continue
        for ds, fld in joined:
            enriched.setdefault(base, {})[f"{ds}_{fld}"] = (ds, fld)
        plans.append((m, base, sql, spans))

    def is_single(sql: str, spans: list) -> bool:
        return len(spans) == 1 and sql.strip() == sql[spans[0][0]:spans[0][1]].strip()

    # Single-aggregate metrics first, so combined metrics can reuse them as inputs.
    plans.sort(key=lambda p: not is_single(p[2], p[3]))
    simple_by_key: dict[tuple[str, str, str], str] = {}
    simple_metrics: dict[str, list[dict]] = {}
    top_level: list[dict] = []
    result_metrics: dict[str, dict] = {}

    def meta(m) -> dict:
        data = {}
        if m.synonyms:
            data["synonyms"] = m.synonyms
        if m.direction:
            data["desired_direction"] = m.direction
        hidden = next((x.get("extended_metadata", {}).get("hidden") for x in osi.get("metrics", [])
                       if x["name"].lower() == m.name), False)
        if hidden:
            data["hidden"] = True
        return {"config": {"meta": data}} if data else {}

    def add_simple(name: str, base: str, agg: str, expr: str, m=None, label=None) -> str:
        key = (base, agg, _norm(expr))
        if key in simple_by_key:
            return simple_by_key[key]
        metric = {"name": name, "type": "simple", "agg": agg, "expr": expr}
        if m is not None:
            metric["label"] = m.display_name
            if m.description:
                metric["description"] = m.description
            metric.update(meta(m))
        else:
            metric["label"] = label or name
            metric["config"] = {"meta": {"hidden": True, "generated_input": True}}
        simple_metrics.setdefault(base, []).append(metric)
        simple_by_key[key] = name
        return name

    for m, base, sql, spans in plans:
        if is_single(sql, spans):
            agg, inner = spans[0][2], spans[0][3]
            dbt_name = add_simple(m.name, base, agg, " ".join(inner.split()), m)
            if dbt_name != m.name:  # identical to an earlier metric: expose it under its own name too
                top_level.append({"name": m.name, "type": "derived", "label": m.display_name,
                                  "expr": dbt_name, "input_metrics": [{"name": dbt_name}], **meta(m)})
                result_metrics[m.name] = {"dbt_metric": m.name, "type": "derived", "inputs": [dbt_name]}
            else:
                result_metrics[m.name] = {"dbt_metric": m.name, "type": "simple", "agg": agg}
            continue
        inputs, template, last = [], [], 0
        for i, (s, e, a, inner_expr) in enumerate(spans):
            template.append(sql[last:s])
            template.append(f"@{i}@")
            last = e
            inputs.append(add_simple(f"{m.name}_input_{i + 1}", base, a, " ".join(inner_expr.split()),
                                     label=f"{m.display_name} (input {i + 1})"))
        template.append(sql[last:])
        shape = " ".join("".join(template).split())
        while re.search(r"\(\s*(@\d+@)\s*\)", shape):  # "(@0@)" -> "@0@" (left over from inlining)
            shape = re.sub(r"\(\s*(@\d+@)\s*\)", r"\1", shape)
        metric: dict = {"name": m.name, "label": m.display_name}
        if m.description:
            metric["description"] = m.description
        if len(inputs) == 2 and _RATIO_RE.match(shape):
            metric.update({"type": "ratio", "numerator": inputs[0], "denominator": inputs[1]})
            result_metrics[m.name] = {"dbt_metric": m.name, "type": "ratio", "inputs": inputs}
        else:
            expr = re.sub(r"@(\d+)@", lambda x: inputs[int(x.group(1))], shape)
            metric.update({"type": "derived", "expr": expr,
                           "input_metrics": [{"name": n} for n in dict.fromkeys(inputs)]})
            result_metrics[m.name] = {"dbt_metric": m.name, "type": "derived", "inputs": inputs}
        metric.update(meta(m))
        top_level.append(metric)

    for base, cols in enriched.items():
        notes.append(f"{base}: metrics use columns of {sorted({d for d, _ in cols.values()})}; generated "
                     f"model {base}_enriched joins in {sorted(cols)} (MetricFlow aggregates one model at a time)")
    for name, info in result_metrics.items():
        if info["type"] in ("ratio", "derived"):
            notes.append(f"metric {name}: became a {info['type']} metric over {info['inputs']}")

    # ------------------------------------------------------------ sources + staging
    tables = []
    for ds in model.datasets.values():
        tables.append({"name": ds.name, "identifier": str(ds.source).split(".")[-1],
                       "description": ds.description or f"Raw {ds.name} table"})
        cols = ",\n    ".join(f"{f.sql} as {f.name}" for f in ds.fields.values())
        files[f"models/staging/stg_{ds.name}.sql"] = (
            f"-- Generated from OSI dataset '{ds.name}' (source {ds.source})\n"
            f"select\n    {cols}\nfrom {{{{ source('raw', '{ds.name}') }}}}\n")
    files["models/staging/_sources.yml"] = _dump({"version": 2, "sources": [{
        "name": "raw",
        "database": f"{{{{ var('source_database', '{source_database}') }}}}",
        "schema": f"{{{{ var('source_schema', '{source_schema}') }}}}",
        "quoting": {"database": False, "schema": False, "identifier": False},
        "tables": tables}]})

    # ------------------------------------------------------------ enriched fact models
    for base, cols in enriched.items():
        edges = []
        for ds in sorted({d for d, _ in cols.values()}):
            for edge in compiler._join_path(base, ds):
                if edge not in edges:
                    edges.append(edge)
        select = [f"    {base}.*"] + [f"    {ds}.{fld} as {col}" for col, (ds, fld) in cols.items()]
        sql = f"-- Generated: {base} plus the columns its OSI metrics read from related datasets\n"
        sql += "select\n" + ",\n".join(select) + f"\nfrom {{{{ ref('stg_{base}') }}}} as {base}"
        for left, right, lcols, rcols in edges:
            cond = " and ".join(f"{left}.{a} = {right}.{b}" for a, b in zip(lcols, rcols))
            sql += f"\nleft join {{{{ ref('stg_{right}') }}}} as {right} on {cond}"
        files[f"models/marts/{base}_enriched.sql"] = sql + "\n"

    # ------------------------------------------------------------ semantic models
    foreign: dict[tuple[str, str], str] = {}
    for r in model.relationships:
        if len(r.from_columns) == 1 and r.cardinality in ("ManyToOne", "OneToOne"):
            foreign[(r.from_ds, r.from_columns[0])] = r.to_ds
        elif len(r.from_columns) > 1:
            notes.append(f"relationship {r.name}: composite keys are not supported by MetricFlow entities; skipped")

    sem_models = []
    for ds in model.datasets.values():
        dbt_model = f"{ds.name}_enriched" if ds.name in enriched else f"stg_{ds.name}"
        columns, time_dim = [], None
        pk = ds.primary_key[0].lower() if len(ds.primary_key) == 1 else None
        if len(ds.primary_key) > 1:
            notes.append(f"{ds.name}: composite primary key; no primary entity generated")
        for f in ds.fields.values():
            col: dict = {"name": f.name}
            if f.description:
                col["description"] = f.description
            if f.name == pk:
                col["entity"] = {"type": "primary", "name": ds.name}
            elif (ds.name, f.name) in foreign:
                col["entity"] = {"type": "foreign", "name": foreign[(ds.name, f.name)]}
            elif f.is_time:
                col["granularity"] = "day"
                col["dimension"] = {"type": "time"}
                time_dim = time_dim or f.name
            elif f.datatype in ("String", "Boolean") and not f.hidden:
                col["dimension"] = {"type": "categorical"}
            else:
                continue
            if f.synonyms:
                col["config"] = {"meta": {"synonyms": f.synonyms}}
            columns.append(col)
        entry: dict = {"name": dbt_model, "description": ds.description or ds.name,
                       "semantic_model": {"enabled": True, "name": ds.name}}
        if time_dim:
            entry["agg_time_dimension"] = time_dim
        entry["columns"] = columns
        if simple_metrics.get(ds.name):
            if not time_dim:
                notes.append(f"{ds.name}: has metrics but no time field; MetricFlow needs an agg_time_dimension")
            entry["metrics"] = simple_metrics[ds.name]
        sem_models.append(entry)
    files["models/marts/_semantic_models.yml"] = _dump({"version": 2, "models": sem_models})
    if top_level:
        files["models/marts/_metrics.yml"] = _dump({"version": 2, "metrics": top_level})

    # ------------------------------------------------------------ time spine + project
    files["models/marts/metricflow_time_spine.sql"] = (
        "-- One row per day; MetricFlow uses it for time-based joins.\n"
        "{{ config(materialized='table') }}\n"
        "select cast(range as date) as date_day\n"
        "from range(date '2020-01-01', date '2031-01-01', interval 1 day)\n")
    files["models/marts/_time_spine.yml"] = _dump({"version": 2, "models": [{
        "name": "metricflow_time_spine", "description": "Daily time spine for MetricFlow.",
        "time_spine": {"standard_granularity_column": "date_day"},
        "columns": [{"name": "date_day", "granularity": "day"}]}]})
    files["dbt_project.yml"] = _dump({
        "name": project_name, "version": "1.0.0", "config-version": 2, "profile": project_name,
        "model-paths": ["models"],
        "models": {project_name: {"staging": {"+materialized": "view"}, "marts": {"+materialized": "table"}}}})
    files["profiles.yml"] = _dump({project_name: {"target": "dev", "outputs": {"dev": {
        "type": "duckdb", "path": "{{ env_var('DBT_DUCKDB_PATH', 'semantic_layer.duckdb') }}",
        "attach": [{"path": "{{ env_var('RETAIL_RAW_DB', 'retail.duckdb') }}",
                    "alias": "raw", "read_only": True}]}}}})
    files["README.md"] = (
        f"# {project_name}\n\nGenerated from the OSI model `{osi.get('name')}` by osi_poc/dbt_metricflow.py.\n\n"
        "Local run (DuckDB):\n\n"
        "```bash\nexport RETAIL_RAW_DB=/path/to/retail.duckdb DBT_PROFILES_DIR=.\n"
        "dbt build --vars '{source_database: raw, source_schema: main}'\n"
        "mf query --metrics net_revenue --group-by customers__region\n```\n\n"
        "For Snowflake, point profiles.yml at Snowflake and drop the vars (sources default to "
        f"{source_database}.{source_schema}). The time spine SQL uses DuckDB's range(); swap it for "
        "dbt.date_spine on other warehouses.\n")

    dims = {f"{ds.name}.{f.name}": f"{ds.name}__{f.name}" for ds in model.datasets.values()
            for f in ds.fields.values()}
    return DbtProject(files, notes, result_metrics, dims)

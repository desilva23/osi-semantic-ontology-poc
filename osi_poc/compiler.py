"""Compile a semantic query (metrics x dimensions x filters) into DuckDB SQL.

Every identifier in the generated SQL comes from the OSI model, never from the
caller: metric, dimension and filter names are checked against the model, and
filter values are passed as bind parameters. That is what makes it safe to let
an LLM drive this compiler.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

import duckdb
import pandas as pd

from .model import Field, Metric, SemanticModel

GRAINS = ("day", "week", "month", "quarter", "year")
OPERATORS = {"=": "=", "!=": "<>", "<>": "<>", ">": ">", ">=": ">=", "<": "<", "<=": "<=",
             "in": "IN", "not in": "NOT IN", "contains": "ILIKE"}


class QueryError(ValueError):
    """Raised when a query asks for something the semantic model does not define."""


@dataclass
class Query:
    metrics: list[str]
    dimensions: list[str] = field(default_factory=list)
    filters: list[dict] = field(default_factory=list)  # {"field": "customers.region", "op": "=", "value": "EMEA"}
    time_grain: str | None = None
    start_date: str | None = None  # inclusive, YYYY-MM-DD, applied to the base dataset's time field
    end_date: str | None = None    # inclusive
    order_by: str | None = None    # a metric name; defaults to ordering by dimensions
    descending: bool = True
    limit: int = 500


@dataclass
class CompiledQuery:
    sql: str
    params: list
    columns: list[str]
    time_field: str | None


class Compiler:
    def __init__(self, model: SemanticModel, source_resolver: Callable[[str], str] | None = None):
        """source_resolver maps a model's source (e.g. RETAIL_DB.PUBLIC.ORDERS) to a table the
        connected database has, so a model written for Snowflake can run on the local DuckDB."""
        self.model = model
        self.resolve = source_resolver or (lambda source: source)
        self._adj: dict[str, list[tuple[str, list[str], list[str]]]] = {}
        self._many_to_one: dict[str, set[str]] = {}  # a -> {b}: each a row has at most one b row
        for r in model.relationships:
            self._adj.setdefault(r.from_ds, []).append((r.to_ds, r.from_columns, r.to_columns))
            self._adj.setdefault(r.to_ds, []).append((r.from_ds, r.to_columns, r.from_columns))
            if r.cardinality in ("ManyToOne", "OneToOne"):
                self._many_to_one.setdefault(r.from_ds, set()).add(r.to_ds)
            if r.cardinality in ("OneToMany", "OneToOne"):
                self._many_to_one.setdefault(r.to_ds, set()).add(r.from_ds)

    def _reachable_many_to_one(self, start: str) -> set[str]:
        seen, stack = {start}, [start]
        while stack:
            for nxt in self._many_to_one.get(stack.pop(), set()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen

    def _base_dataset(self, metrics: list[Metric]) -> str:
        """The grain of the query: the dataset from which every other referenced dataset is
        reachable through many-to-one joins only, so joins never fan out and double count."""
        referenced = list(dict.fromkeys(ds for m in metrics for ds, _ in m.refs))
        for candidate in referenced:
            if set(referenced) <= self._reachable_many_to_one(candidate):
                return candidate
        raise QueryError(
            f"Metrics {[m.name for m in metrics]} span datasets {referenced} with no common grain; "
            "query them separately")

    # ------------------------------------------------------------ resolution
    def _metric(self, name: str) -> Metric:
        m = self.model.metrics.get(name.lower().strip())
        if m is None:
            raise QueryError(f"Unknown metric '{name}'. Valid metrics: {', '.join(self.model.metrics)}")
        return m

    def _field(self, qualified: str) -> Field:
        try:
            return self.model.field(qualified.strip())
        except KeyError:
            valid = ", ".join(f.qualified for f in self.model.dimensions())
            raise QueryError(f"Unknown field '{qualified}'. Use dataset.field, one of: {valid}") from None

    def _time_field(self, base: str) -> Field | None:
        return next((f for f in self.model.datasets[base].fields.values() if f.is_time), None)

    def _join_path(self, base: str, target: str) -> list[tuple[str, str, list[str], list[str]]]:
        """Shortest join path base -> target as (left, right, left_cols, right_cols) edges."""
        prev: dict[str, tuple[str, list[str], list[str]]] = {}
        seen, queue = {base}, deque([base])
        while queue:
            node = queue.popleft()
            if node == target:
                break
            for nxt, lcols, rcols in self._adj.get(node, []):
                if nxt not in seen:
                    seen.add(nxt)
                    prev[nxt] = (node, lcols, rcols)
                    queue.append(nxt)
        if target not in seen:
            raise QueryError(f"No relationship path from '{base}' to '{target}' in the semantic model")
        path, node = [], target
        while node != base:
            left, lcols, rcols = prev[node]
            path.append((left, node, lcols, rcols))
            node = left
        return list(reversed(path))

    @staticmethod
    def _coerce(f: Field, value):
        def one(v):
            if f.datatype == "Integer":
                return int(v)
            if f.datatype in ("Decimal", "Float"):
                return float(v)
            if f.datatype == "Boolean":
                return v if isinstance(v, bool) else str(v).strip().lower() in ("true", "1", "yes", "t")
            if f.datatype == "Date":
                return date.fromisoformat(str(v)[:10])
            return str(v)
        try:
            return [one(v) for v in value] if isinstance(value, list) else one(value)
        except (TypeError, ValueError) as exc:
            raise QueryError(f"Value {value!r} is not a valid {f.datatype} for {f.qualified}") from exc

    # --------------------------------------------------------------- compile
    def compile(self, q: Query) -> CompiledQuery:
        if not q.metrics:
            raise QueryError("At least one metric is required")
        metrics = [self._metric(m) for m in q.metrics]
        base = self._base_dataset(metrics)
        dims = [self._field(d) for d in q.dimensions]
        filters = [(self._field(f["field"]), str(f.get("op", "=")).lower().strip(), f.get("value"))
                   for f in q.filters]
        if q.time_grain and q.time_grain not in GRAINS:
            raise QueryError(f"time_grain must be one of {GRAINS}")
        time_field = self._time_field(base)
        if (q.start_date or q.end_date) and time_field is None:
            raise QueryError(f"Dataset '{base}' has no time field to filter dates on")

        needed = {base} | {ds for m in metrics for ds, _ in m.refs} | {f.dataset for f in dims} \
            | {f.dataset for f, _, _ in filters}
        joins: list[tuple[str, str, list[str], list[str]]] = []
        for ds in sorted(needed - {base}):
            for edge in self._join_path(base, ds):
                if edge[1] not in {j[1] for j in joins}:
                    joins.append(edge)
        used = [base] + [j[1] for j in joins]

        ctes = []
        for ds_name in used:
            ds = self.model.datasets[ds_name]
            cols = ",\n        ".join(f'{f.sql} AS "{f.name}"' for f in ds.fields.values())
            ctes.append(f'"ds_{ds_name}" AS (\n    SELECT\n        {cols}\n    FROM {self.resolve(ds.source)}\n)')

        select, group, columns = [], [], []
        for f in dims:
            alias = f.name if [d.name for d in dims].count(f.name) == 1 else f"{f.dataset}_{f.name}"
            expr = f'{f.dataset}."{f.name}"'
            if f.is_time and q.time_grain:
                expr = f"date_trunc('{q.time_grain}', {expr})::DATE"
                alias = f"{alias}_{q.time_grain}"
            select.append(f'{expr} AS "{alias}"')
            group.append(str(len(select)))
            columns.append(alias)
        for m in metrics:
            select.append(f'{m.sql} AS "{m.name}"')
            columns.append(m.name)

        where, params = [], []
        if time_field is not None and q.start_date:
            where.append(f'{base}."{time_field.name}" >= ?')
            params.append(self._coerce(time_field, q.start_date))
        if time_field is not None and q.end_date:
            where.append(f'{base}."{time_field.name}" <= ?')
            params.append(self._coerce(time_field, q.end_date))
        for f, op, value in filters:
            if op not in OPERATORS:
                raise QueryError(f"Operator '{op}' not supported; use one of {list(OPERATORS)}")
            col = f'{f.dataset}."{f.name}"'
            if op in ("in", "not in"):
                values = value if isinstance(value, list) else [value]
                where.append(f"{col} {OPERATORS[op]} ({', '.join('?' for _ in values)})")
                params.extend(self._coerce(f, values))
            elif op == "contains":
                where.append(f"CAST({col} AS VARCHAR) ILIKE ?")
                params.append(f"%{value}%")
            else:
                where.append(f"{col} {OPERATORS[op]} ?")
                params.append(self._coerce(f, value))

        sql = "WITH\n" + ",\n".join(ctes) + "\nSELECT\n    " + ",\n    ".join(select)
        sql += f'\nFROM "ds_{base}" AS {base}'
        for left, right, lcols, rcols in joins:
            cond = " AND ".join(f'{left}."{lc}" = {right}."{rc}"' for lc, rc in zip(lcols, rcols))
            sql += f'\nLEFT JOIN "ds_{right}" AS {right} ON {cond}'
        if where:
            sql += "\nWHERE " + "\n  AND ".join(where)
        if group:
            sql += "\nGROUP BY " + ", ".join(group)
        if q.order_by:
            self._metric(q.order_by)
            sql += f'\nORDER BY "{q.order_by.lower()}" {"DESC" if q.descending else "ASC"} NULLS LAST'
        elif group:
            sql += "\nORDER BY " + ", ".join(group)
        sql += f"\nLIMIT {max(1, min(int(q.limit), 10_000))}"
        return CompiledQuery(sql, params, columns, time_field.qualified if time_field else None)


def execute(conn: duckdb.DuckDBPyConnection, compiled: CompiledQuery) -> pd.DataFrame:
    return conn.execute(compiled.sql, compiled.params).df()

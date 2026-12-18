"""Structural and reference validation of an OSI semantic model.

This checks the parts of the Ossie 0.3.0.dev0 core spec this POC relies on
(required keys, enums, name uniqueness, cross-references) and then test-compiles
every metric against DuckDB. For full spec compliance, also run the official
validator from github.com/apache/ossie:  uv run validation/validate.py <file>

Usage:  uv run python -m osi_poc.validate [path/to/model.yaml]
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

import duckdb
import yaml

from . import DB_PATH, MODEL_PATH
from .model import SemanticModel, sql_refs

TOP_KEYS = {"version", "name", "description", "ai_context", "datasets", "relationships",
            "metrics", "nonportable_extensions"}
DATATYPES = {"String", "Integer", "Decimal", "Float", "Boolean", "Date", "Time", "DateTime",
             "DateTimeTz", "Opaque"}
CARDINALITIES = {"ManyToOne", "OneToMany", "OneToOne"}
DIRECTIONS = {"higher_is_better", "lower_is_better", "neutral"}


@dataclass
class Issue:
    level: str  # "error" | "warning"
    path: str
    message: str

    def __str__(self) -> str:
        return f"[{self.level.upper()}] {self.path}: {self.message}"


def _expr_ok(expr) -> bool:
    return isinstance(expr, dict) and bool(expr.get("sql") or expr.get("nonportable_dialects"))


def validate(raw: dict, conn: duckdb.DuckDBPyConnection | None = None,
             source_resolver=None) -> list[Issue]:
    issues: list[Issue] = []
    err = lambda p, m: issues.append(Issue("error", p, m))  # noqa: E731
    warn = lambda p, m: issues.append(Issue("warning", p, m))  # noqa: E731

    if not isinstance(raw, dict):
        return [Issue("error", "$", "document must be a mapping")]
    for key in ("version", "name", "datasets"):
        if key not in raw:
            err("$", f"missing required key '{key}'")
    for key in set(raw) - TOP_KEYS:
        err("$", f"unknown top-level key '{key}' (spec 0.3 has no 'semantic_model' wrapper)")
    if not isinstance(raw.get("version"), str):
        err("$.version", "must be a string, e.g. \"0.3.0.dev0\"")
    elif "dev" in raw["version"]:
        warn("$.version", f"{raw['version']} is a draft spec version; schema may still change")
    if not raw.get("datasets"):
        err("$.datasets", "must be a non-empty list")
        return issues

    fields_by_ds: dict[str, set[str]] = {}
    for i, d in enumerate(raw["datasets"]):
        p = f"$.datasets[{i}]"
        name = str(d.get("name", "")).lower()
        if not name:
            err(p, "missing 'name'")
        if name in fields_by_ds:
            err(p, f"duplicate dataset name '{name}'")
        if "source" not in d:
            err(p, "missing 'source'")
        names: set[str] = set()
        for j, f in enumerate(d.get("fields", []) or []):
            fp = f"{p}.fields[{j}]"
            fname = str(f.get("name", "")).lower()
            if not fname:
                err(fp, "missing 'name'")
            elif fname in names:
                err(fp, f"duplicate field '{fname}'")
            names.add(fname)
            if not _expr_ok(f.get("expression")):
                err(fp, "expression needs 'sql' or 'nonportable_dialects'")
            if f.get("datatype") and f["datatype"] not in DATATYPES:
                err(fp, f"datatype '{f['datatype']}' not in {sorted(DATATYPES)}")
            if set(f.get("dimension") or {}) - {"is_time"}:
                err(fp, "dimension only allows 'is_time'")
            if "desired_direction" in (f.get("extended_metadata") or {}):
                err(fp, "desired_direction is a metric property, not a field property")
            if not f.get("description"):
                warn(fp, "no description (AI agents rely on descriptions)")
        fields_by_ds[name] = names
        for pk in d.get("primary_key", []) or []:
            if pk.lower() not in names:
                err(f"{p}.primary_key", f"'{pk}' is not a field of {name}")

    for i, r in enumerate(raw.get("relationships", []) or []):
        p = f"$.relationships[{i}]"
        for key in ("name", "from", "to", "from_columns", "to_columns"):
            if key not in r:
                err(p, f"missing '{key}'")
        frm, to = str(r.get("from", "")).lower(), str(r.get("to", "")).lower()
        for side, ds, cols in (("from", frm, r.get("from_columns", [])), ("to", to, r.get("to_columns", []))):
            if ds not in fields_by_ds:
                err(p, f"{side} dataset '{ds}' does not exist")
                continue
            for c in cols:
                if c.lower() not in fields_by_ds[ds]:
                    err(p, f"{side}_columns: '{c}' is not a field of {ds}")
        if len(r.get("from_columns", [])) != len(r.get("to_columns", [])):
            err(p, "from_columns and to_columns must have the same length")
        if r.get("cardinality", "ManyToOne") not in CARDINALITIES:
            err(p, f"cardinality must be one of {sorted(CARDINALITIES)}")

    metric_names: set[str] = set()
    for i, m in enumerate(raw.get("metrics", []) or []):
        p = f"$.metrics[{i}]"
        mname = str(m.get("name", "")).lower()
        if not mname:
            err(p, "missing 'name'")
        if mname in metric_names:
            err(p, f"duplicate metric '{mname}'")
        metric_names.add(mname)
        if not _expr_ok(m.get("expression")):
            err(p, "expression needs 'sql' or 'nonportable_dialects'")
            continue
        direction = (m.get("extended_metadata") or {}).get("desired_direction")
        if direction and direction not in DIRECTIONS:
            err(p, f"desired_direction must be one of {sorted(DIRECTIONS)}")
        refs = sql_refs(m["expression"].get("sql", ""))
        if not refs:
            err(p, "model-scoped metrics must reference fields as dataset.field")
        for ds, fld in refs:
            if fld not in fields_by_ds.get(ds, set()):
                err(p, f"reference '{ds}.{fld}' does not resolve to a field")
        if not m.get("description"):
            warn(p, "no description (AI agents rely on descriptions)")

    if conn is not None and not any(x.level == "error" for x in issues):
        from .compiler import Compiler, Query  # local import: compiler depends on the model
        model = SemanticModel.from_dict(raw)
        compiler = Compiler(model, source_resolver)
        for name in model.metrics:
            try:
                compiled = compiler.compile(Query(metrics=[name]))
                conn.execute("EXPLAIN " + compiled.sql, compiled.params)
            except Exception as exc:  # noqa: BLE001 - surface any compile/binder error
                err(f"$.metrics[{name}]", f"does not compile against the database: {exc}")
    return issues


def main(argv: list[str]) -> int:
    path = argv[1] if len(argv) > 1 else MODEL_PATH
    with open(path) as fh:
        raw = yaml.safe_load(fh)
    conn = duckdb.connect(str(DB_PATH), read_only=True) if DB_PATH.exists() else None
    issues = validate(raw, conn)
    for issue in issues:
        print(issue)
    errors = sum(i.level == "error" for i in issues)
    print(f"{path}: {errors} error(s), {len(issues) - errors} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

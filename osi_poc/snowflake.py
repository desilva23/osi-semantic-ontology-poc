"""Convert between Snowflake semantic views (YAML form) and OSI / Apache Ossie 0.3.0.dev0.

Mapping (follows the rules of the official converter in github.com/apache/ossie-converters,
snowflake/, so the two should agree; this version is self-contained so the demo runs anywhere):

    Snowflake semantic view                 OSI
    -----------------------                 ---
    tables[]                            ->  datasets[]
      base_table {database,schema,table}->    source "DB.SCHEMA.TABLE"
      primary_key.columns / unique_keys ->    primary_key / unique_keys
      dimensions / time_dimensions      ->    fields (dimension.is_time false / true)
      facts                             ->    fields
      synonyms, description             ->    ai_context.synonyms, description
      access_modifier: private_access   ->    extended_metadata.hidden: true
      table metrics                     ->  metrics (lifted to model level)
    metrics[] (view-level, derived)     ->  metrics, with references to other metrics
                                            inlined, because OSI model-level metrics
                                            cannot reference metrics
    relationships[] left/right_table    ->  relationships from/to, ManyToOne
    module_custom_instructions          ->  ai_context.instructions
    data_type                           ->  datatype (NUMBER(p,0) -> Integer, ...)

Snowflake-only details (fact vs dimension, exact data_type, sample_values, is_enum,
filters, verified_queries, the original un-inlined metric expression, which table a
metric lives on) are kept in `nonportable_extensions` with vendor_name SNOWFLAKE, so
Snowflake -> OSI -> Snowflake round-trips without loss, while other OSI tools can
ignore them.
"""

from __future__ import annotations

import re
from typing import Any

OSI_VERSION = "0.3.0.dev0"
VENDOR = "SNOWFLAKE"
NUMERIC_TYPES = {"Integer", "Decimal", "Float"}
OSI_TO_SF_TYPES = {"String": "VARCHAR", "Integer": "NUMBER(38,0)", "Decimal": "NUMBER(38,6)",
                   "Float": "FLOAT", "Boolean": "BOOLEAN", "Date": "DATE", "Time": "TIME",
                   "DateTime": "TIMESTAMP_NTZ", "DateTimeTz": "TIMESTAMP_TZ"}
_COLUMN_EXTRAS = ("data_type", "sample_values", "is_enum", "cortex_search_service", "labels",
                  "access_modifier", "tags")
_VIEW_EXTRAS = ("execute_as", "imports", "variables", "max_staleness", "tags", "custom_instructions")
_STRING_RE = re.compile(r"'(?:[^']|'')*'")


def sf_type_to_osi(data_type: str | None) -> str | None:
    if not data_type:
        return None
    t = data_type.upper().replace(" ", "")
    num = re.match(r"(NUMBER|NUMERIC|DECIMAL)\((\d+)(?:,(\d+))?\)", t)
    if num:
        return "Integer" if (num.group(3) or "0") == "0" else "Decimal"
    base = re.match(r"[A-Z_]+", t).group(0)
    if base in ("NUMBER", "NUMERIC", "DECIMAL", "INT", "INTEGER", "BIGINT", "SMALLINT", "TINYINT", "BYTEINT"):
        return "Integer"
    if base in ("FLOAT", "FLOAT4", "FLOAT8", "DOUBLE", "REAL"):
        return "Float"
    if base in ("VARCHAR", "STRING", "TEXT", "CHAR", "CHARACTER"):
        return "String"
    if base == "BOOLEAN":
        return "Boolean"
    if base == "DATE":
        return "Date"
    if base == "TIME":
        return "Time"
    if base in ("TIMESTAMP_TZ", "TIMESTAMP_LTZ"):
        return "DateTimeTz"
    if base in ("TIMESTAMP", "TIMESTAMP_NTZ", "DATETIME"):
        return "DateTime"
    return "Opaque"


def _ext(obj: dict) -> dict:
    for e in obj.get("nonportable_extensions") or []:
        if e.get("vendor_name") == VENDOR:
            return e.get("data") or {}
    return {}


def _with_ext(obj: dict, data: dict) -> dict:
    data = {k: v for k, v in data.items() if v is not None}
    if data:
        obj["nonportable_extensions"] = [{"vendor_name": VENDOR, "data": data}]
    return obj


def _ai(obj: dict) -> tuple[str, list[str]]:
    ctx = obj.get("ai_context")
    if isinstance(ctx, str):
        return ctx, []
    if isinstance(ctx, dict):
        return ctx.get("instructions") or "", list(ctx.get("synonyms") or [])
    return "", []


# --------------------------------------------------------------- inlining
def _inline(expr: str, table_metrics: dict[str, str], view_metrics: dict[str, str], depth: int = 0) -> str:
    """Replace references to other metrics (orders.net_revenue, or a bare view-level metric
    name) with their expressions, recursively. OSI model-level metrics can only reference
    fields, so derived Snowflake metrics have to be expanded."""
    if depth > 10:
        raise ValueError(f"Metric references are nested too deeply or circular: {expr}")
    literals: list[str] = []

    def keep(m: re.Match) -> str:
        literals.append(m.group(0))
        return f"\x00{len(literals) - 1}\x00"

    body = _STRING_RE.sub(keep, expr)
    changed = False

    def qualified(m: re.Match) -> str:
        nonlocal changed
        key = f"{m.group(1).lower()}.{m.group(2).lower()}"
        if key in table_metrics:
            changed = True
            return f"({table_metrics[key]})"
        return m.group(0)

    body = re.sub(r"\b([A-Za-z_]\w*)\.([A-Za-z_]\w*)\b", qualified, body)
    for name, sub in view_metrics.items():
        pattern = rf"(?<![\w.]){re.escape(name)}\b(?!\s*\.)"
        if re.search(pattern, body, re.I):
            changed = True
            body = re.sub(pattern, lambda _m, s=sub: f"({s})", body, flags=re.I)
    body = re.sub(r"\x00(\d+)\x00", lambda m: literals[int(m.group(1))], body)
    return _inline(body, table_metrics, view_metrics, depth + 1) if changed else body


# ------------------------------------------------------- Snowflake -> OSI
def snowflake_to_osi(sv: dict) -> tuple[dict, list[str]]:
    """Convert a Snowflake semantic view (parsed YAML) to an OSI document. Returns (osi, notes)."""
    notes: list[str] = []
    tables = sv.get("tables") or []

    table_metrics = {f"{t['name'].lower()}.{m['name'].lower()}": m["expr"]
                     for t in tables for m in t.get("metrics") or []}
    view_metrics = {m["name"].lower(): m["expr"] for m in sv.get("metrics") or []}

    datasets, filters = [], {}
    for t in tables:
        bt = t.get("base_table") or {}
        if "definition" in bt:
            source: Any = {"kind": "query", "sql": bt["definition"]}
            notes.append(f"{t['name']}: base_table.definition (SQL query) mapped to a query source")
        else:
            source = ".".join(str(bt[k]) for k in ("database", "schema", "table") if bt.get(k))
        ds: dict[str, Any] = {"name": t["name"], "source": source}
        if (t.get("primary_key") or {}).get("columns"):
            ds["primary_key"] = list(t["primary_key"]["columns"])
        if t.get("unique_keys"):
            ds["unique_keys"] = [list(u["columns"]) for u in t["unique_keys"]]
        if t.get("description"):
            ds["description"] = t["description"]
        if t.get("synonyms"):
            ds["ai_context"] = {"synonyms": list(t["synonyms"])}
        fields = []
        for kind, key in (("dimension", "dimensions"), ("time_dimension", "time_dimensions"), ("fact", "facts")):
            for c in t.get(key) or []:
                f: dict[str, Any] = {"name": c["name"], "expression": {"sql": c["expr"]}}
                dt = sf_type_to_osi(c.get("data_type"))
                if dt:
                    f["datatype"] = dt
                f["dimension"] = {"is_time": kind == "time_dimension"}
                if c.get("description"):
                    f["description"] = c["description"]
                if c.get("synonyms"):
                    f["ai_context"] = {"synonyms": list(c["synonyms"])}
                if c.get("access_modifier") == "private_access":
                    f["extended_metadata"] = {"hidden": True}
                fields.append(_with_ext(f, {"kind": kind, **{k: c[k] for k in _COLUMN_EXTRAS if k in c}}))
        ds["fields"] = fields
        if t.get("filters"):
            filters[t["name"]] = t["filters"]
            notes.append(f"{t['name']}: {len(t['filters'])} filter(s) kept as SNOWFLAKE extension "
                         "(OSI has no named filters)")
        if t.get("tags"):
            notes.append(f"{t['name']}: tags kept as SNOWFLAKE extension")
        datasets.append(_with_ext(ds, {"tags": t.get("tags")}) if t.get("tags") else ds)

    relationships = []
    for r in sv.get("relationships") or []:
        cols = r.get("relationship_columns") or []
        rel = {"name": r["name"], "from": r["left_table"], "to": r["right_table"],
               "from_columns": [c["left_column"] for c in cols],
               "to_columns": [c["right_column"] for c in cols],
               "cardinality": "ManyToOne"}
        special = [c for c in cols if c.get("type")]
        if special:
            notes.append(f"relationship {r['name']}: asof/range join kept as SNOWFLAKE extension; "
                         "portable OSI consumers will treat it as an equality join")
        relationships.append(_with_ext(rel, {"relationship_columns": cols} if special else {}))

    metrics = []

    def add_metric(m: dict, table: str | None) -> None:
        sql = _inline(m["expr"], table_metrics, {k: v for k, v in view_metrics.items() if k != m["name"].lower()})
        out: dict[str, Any] = {"name": m["name"], "expression": {"sql": sql}}
        if m.get("description"):
            out["description"] = m["description"]
        if m.get("synonyms"):
            out["ai_context"] = {"synonyms": list(m["synonyms"])}
        if m.get("access_modifier") == "private_access":
            out["extended_metadata"] = {"hidden": True}
        if sql != m["expr"]:
            notes.append(f"metric {m['name']}: references to other metrics inlined "
                         "(original expression kept as SNOWFLAKE extension)")
        if m.get("non_additive_dimensions"):
            notes.append(f"metric {m['name']}: non_additive_dimensions has no OSI equivalent; "
                         "kept as SNOWFLAKE extension")
        metrics.append(_with_ext(out, {
            "table": table, "expr": m["expr"] if sql != m["expr"] else None,
            **{k: m[k] for k in ("access_modifier", "using_relationships", "non_additive_dimensions", "tags")
               if k in m}}))

    for t in tables:
        for m in t.get("metrics") or []:
            add_metric(m, t["name"])
    for m in sv.get("metrics") or []:
        add_metric(m, None)
    if any(t.get("metrics") for t in tables):
        notes.append("table-level metrics lifted to OSI model-level metrics (home table kept as extension)")

    mci = sv.get("module_custom_instructions") or {}
    instructions = mci.get("sql_generation") or sv.get("custom_instructions") or ""
    osi: dict[str, Any] = {"version": OSI_VERSION, "name": sv["name"]}
    if sv.get("description"):
        osi["description"] = sv["description"]
    if instructions:
        osi["ai_context"] = {"instructions": instructions}
    osi["datasets"] = datasets
    if relationships:
        osi["relationships"] = relationships
    if metrics:
        osi["metrics"] = metrics
    view_ext = {"filters": filters or None,
                "module_custom_instructions": mci or None,
                "verified_queries": sv.get("verified_queries"),
                **{k: sv[k] for k in _VIEW_EXTRAS if k in sv}}
    if sv.get("verified_queries"):
        notes.append(f"{len(sv['verified_queries'])} verified quer(y/ies) kept as SNOWFLAKE extension")
    for k in _VIEW_EXTRAS:
        if k in sv:
            notes.append(f"view setting '{k}' kept as SNOWFLAKE extension")
    return _with_ext(osi, view_ext), notes


# ------------------------------------------------------- OSI -> Snowflake
def _base_table(source: Any, database: str, schema: str) -> dict:
    if isinstance(source, dict):
        if source.get("kind") == "query":
            return {"definition": source["sql"]}
        parts = list(source.get("identifier", []))
    else:
        parts = str(source).split(".")
    if len(parts) >= 3:
        return {"database": parts[-3], "schema": parts[-2], "table": parts[-1]}
    return {"database": database, "schema": schema, "table": parts[-1].upper()}


def osi_to_snowflake(osi: dict, database: str = "RETAIL_DB", schema: str = "PUBLIC") -> tuple[dict, list[str]]:
    """Convert an OSI document to a Snowflake semantic view (YAML-ready dict). Returns (view, notes).

    Two-part sources like DuckDB's `main.orders` are placed in `database`.`schema`."""
    notes: list[str] = []
    view_ext = _ext(osi)
    key_cols = {(r["from"].lower(), c.lower()) for r in osi.get("relationships") or [] for c in r["from_columns"]}
    key_cols |= {(r["to"].lower(), c.lower()) for r in osi.get("relationships") or [] for c in r["to_columns"]}

    tables: dict[str, dict] = {}
    for ds in osi["datasets"]:
        name = ds["name"]
        bt = _base_table(ds["source"], database, schema)
        if not isinstance(ds["source"], dict) and len(str(ds["source"]).split(".")) < 3:
            notes.append(f"{name}: source '{ds['source']}' placed in {database}.{schema}.{bt['table']}")
        pk = [c.lower() for c in ds.get("primary_key") or []]
        t: dict[str, Any] = {"name": name}
        if ds.get("description"):
            t["description"] = ds["description"]
        t["base_table"] = bt
        if pk:
            t["primary_key"] = {"columns": list(ds["primary_key"])}
        uks = [u for u in ds.get("unique_keys") or [] if [c.lower() for c in u] != pk]
        if uks:
            t["unique_keys"] = [{"columns": list(u)} for u in uks]
        _, syn = _ai(ds)
        if syn:
            t["synonyms"] = syn
        groups: dict[str, list] = {"dimensions": [], "time_dimensions": [], "facts": []}
        for f in ds.get("fields") or []:
            ext = _ext(f)
            dtype = f.get("datatype")
            is_time = (f.get("dimension") or {}).get("is_time", dtype in ("Date", "Time", "DateTime", "DateTimeTz"))
            kind = ext.get("kind")
            if kind is None:
                if is_time:
                    kind = "time_dimension"
                elif dtype in NUMERIC_TYPES and (name.lower(), f["name"].lower()) not in key_cols \
                        and f["name"].lower() not in pk and not f["name"].lower().endswith("_id"):
                    kind = "fact"
                else:
                    kind = "dimension"
            expr = f["expression"].get("sql")
            for d in f["expression"].get("nonportable_dialects") or []:
                if d.get("dialect") == VENDOR:
                    expr = d["expression"]
            c: dict[str, Any] = {"name": f["name"], "expr": expr}
            sf_type = ext.get("data_type") or OSI_TO_SF_TYPES.get(dtype or "")
            if sf_type:
                c["data_type"] = sf_type
            if f.get("description"):
                c["description"] = f["description"]
            instr, syn = _ai(f)
            if syn:
                c["synonyms"] = syn
            if instr:
                notes.append(f"{name}.{f['name']}: ai_context.instructions has no column-level "
                             "equivalent in Snowflake; dropped")
            for k in _COLUMN_EXTRAS:
                if k in ext and k != "data_type":
                    c[k] = ext[k]
            if (f.get("extended_metadata") or {}).get("hidden") and "access_modifier" not in c:
                if kind == "fact":
                    c["access_modifier"] = "private_access"
                else:
                    notes.append(f"{name}.{f['name']}: hidden dimension exported as public "
                                 "(Snowflake only supports private facts and metrics)")
            groups[f"{kind}s"].append(c)
        for key, cols in groups.items():
            if cols:
                t[key] = cols
        tables[name.lower()] = t

    view_metrics = []
    for m in osi.get("metrics") or []:
        ext = _ext(m)
        sm: dict[str, Any] = {"name": m["name"], "expr": ext.get("expr") or m["expression"].get("sql")}
        if m.get("description"):
            sm["description"] = m["description"]
        instr, syn = _ai(m)
        if syn:
            sm["synonyms"] = syn
        for k in ("access_modifier", "using_relationships", "non_additive_dimensions", "tags"):
            if k in ext:
                sm[k] = ext[k]
        if (m.get("extended_metadata") or {}).get("hidden") and "access_modifier" not in sm:
            sm["access_modifier"] = "private_access"
        home = (ext.get("table") or "").lower()
        if home and home in tables:
            tables[home].setdefault("metrics", []).append(sm)
        else:
            view_metrics.append(sm)
    if any(not _ext(m).get("table") for m in osi.get("metrics") or []):
        notes.append("OSI model-level metrics exported as Snowflake view-level metrics")

    for tname, flist in (view_ext.get("filters") or {}).items():
        if tname.lower() in tables:
            tables[tname.lower()]["filters"] = flist

    relationships = []
    for r in osi.get("relationships") or []:
        left, right, lcols, rcols = r["from"], r["to"], r["from_columns"], r["to_columns"]
        card = r.get("cardinality", "ManyToOne")
        if card == "OneToMany":
            left, right, lcols, rcols = right, left, rcols, lcols
        elif card == "OneToOne":
            notes.append(f"relationship {r['name']}: OneToOne exported with 'from' as left_table")
        cols = _ext(r).get("relationship_columns") or [
            {"left_column": a, "right_column": b} for a, b in zip(lcols, rcols)]
        relationships.append({"name": r["name"], "left_table": left, "right_table": right,
                              "relationship_columns": cols})
        if r.get("ai_context"):
            notes.append(f"relationship {r['name']}: ai_context dropped (no Snowflake equivalent)")

    sv: dict[str, Any] = {"name": osi["name"]}
    if osi.get("description"):
        sv["description"] = osi["description"]
    sv["tables"] = list(tables.values())
    if relationships:
        sv["relationships"] = relationships
    if view_metrics:
        sv["metrics"] = view_metrics
    instr, _ = _ai(osi)
    mci = view_ext.get("module_custom_instructions") or ({"sql_generation": instr} if instr else None)
    if mci:
        sv["module_custom_instructions"] = mci
    if view_ext.get("verified_queries"):
        sv["verified_queries"] = view_ext["verified_queries"]
    for k in _VIEW_EXTRAS:
        if k in view_ext:
            sv[k] = view_ext[k]
    for e in osi.get("nonportable_extensions") or []:
        if e.get("vendor_name") != VENDOR:
            notes.append(f"nonportable extension '{e.get('vendor_name')}' has no Snowflake meaning; dropped")
    return sv, notes


# ------------------------------------------------------------------ diff
def structural_diff(a: Any, b: Any, path: str = "$") -> list[str]:
    """Differences between two parsed YAML documents. Lists of named items match by name."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in list(a) + [k for k in b if k not in a]:
            if k not in b:
                out.append(f"{path}.{k}: missing after conversion")
            elif k not in a:
                out.append(f"{path}.{k}: added by conversion")
            else:
                out += structural_diff(a[k], b[k], f"{path}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if all(isinstance(x, dict) and "name" in x for x in a + b):
            an, bn = {x["name"]: x for x in a}, {x["name"]: x for x in b}
            out = [f"{path}[{n}]: missing after conversion" for n in an if n not in bn]
            out += [f"{path}[{n}]: added by conversion" for n in bn if n not in an]
            for n in an:
                if n in bn:
                    out += structural_diff(an[n], bn[n], f"{path}[{n}]")
            return out
        if len(a) != len(b):
            return [f"{path}: {len(a)} item(s) -> {len(b)} item(s)"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in structural_diff(x, y, f"{path}[{i}]")]
    return [] if a == b else [f"{path}: {a!r} -> {b!r}"]

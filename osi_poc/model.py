"""Load an OSI (Apache Ossie) semantic model YAML into typed Python objects."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

_REF_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\b")
_STRING_RE = re.compile(r"'(?:[^']|'')*'")


def sql_refs(sql: str) -> list[tuple[str, str]]:
    """Return the `dataset.field` references in an expression, in order, without duplicates."""
    seen: dict[tuple[str, str], None] = {}
    for ds, fld in _REF_RE.findall(_STRING_RE.sub("''", sql)):
        seen.setdefault((ds.lower(), fld.lower()), None)
    return list(seen)


def _ai(ctx: Any) -> tuple[str, list[str]]:
    """Normalise ai_context (string or object) into (instructions, synonyms)."""
    if isinstance(ctx, str):
        return ctx, []
    if isinstance(ctx, dict):
        return ctx.get("instructions", "") or "", list(ctx.get("synonyms", []) or [])
    return "", []


@dataclass
class Field:
    dataset: str
    name: str
    sql: str
    datatype: str | None
    description: str
    is_time: bool
    synonyms: list[str]
    instructions: str
    hidden: bool

    @property
    def qualified(self) -> str:
        return f"{self.dataset}.{self.name}"


@dataclass
class Dataset:
    name: str
    source: str
    primary_key: list[str]
    description: str
    synonyms: list[str]
    instructions: str
    fields: dict[str, Field] = field(default_factory=dict)


@dataclass
class Relationship:
    name: str
    from_ds: str
    to_ds: str
    from_columns: list[str]
    to_columns: list[str]
    cardinality: str


@dataclass
class Metric:
    name: str
    sql: str
    display_name: str
    description: str
    datatype: str | None
    synonyms: list[str]
    instructions: str
    direction: str | None

    @property
    def refs(self) -> list[tuple[str, str]]:
        return sql_refs(self.sql)


@dataclass
class SemanticModel:
    raw: dict
    version: str
    name: str
    description: str
    instructions: str
    datasets: dict[str, Dataset]
    relationships: list[Relationship]
    metrics: dict[str, Metric]

    @classmethod
    def load(cls, path: str | Path) -> "SemanticModel":
        raw = yaml.safe_load(Path(path).read_text())
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict) -> "SemanticModel":
        datasets: dict[str, Dataset] = {}
        for d in raw.get("datasets", []):
            instr, syn = _ai(d.get("ai_context"))
            src = d["source"]
            if isinstance(src, dict):  # object form: {kind: table, identifier: [db, schema, table]}
                src = ".".join(src["identifier"])
            ds = Dataset(d["name"].lower(), src, list(d.get("primary_key", [])),
                         (d.get("description") or "").strip(), syn, instr)
            for f in d.get("fields", []) or []:
                f_instr, f_syn = _ai(f.get("ai_context"))
                datatype = f.get("datatype")
                is_time = (f.get("dimension") or {}).get(
                    "is_time", datatype in {"Date", "Time", "DateTime", "DateTimeTz"})
                expr = f["expression"]
                sql = expr.get("sql") or expr["nonportable_dialects"][0]["expression"]
                ds.fields[f["name"].lower()] = Field(
                    ds.name, f["name"].lower(), sql, datatype, (f.get("description") or "").strip(),
                    bool(is_time), f_syn, f_instr, bool((f.get("extended_metadata") or {}).get("hidden")))
            datasets[ds.name] = ds

        rels = [Relationship(r["name"], r["from"].lower(), r["to"].lower(),
                             [c.lower() for c in r["from_columns"]], [c.lower() for c in r["to_columns"]],
                             r.get("cardinality", "ManyToOne"))
                for r in raw.get("relationships", []) or []]

        metrics: dict[str, Metric] = {}
        for m in raw.get("metrics", []) or []:
            instr, syn = _ai(m.get("ai_context"))
            expr = m["expression"]
            metrics[m["name"].lower()] = Metric(
                m["name"].lower(), " ".join((expr.get("sql") or "").split()),
                m.get("display_name") or m["name"], (m.get("description") or "").strip(),
                m.get("datatype"), syn, instr, (m.get("extended_metadata") or {}).get("desired_direction"))

        instr, _ = _ai(raw.get("ai_context"))
        return cls(raw, str(raw.get("version")), raw.get("name", ""), (raw.get("description") or "").strip(),
                   " ".join(instr.split()), datasets, rels, metrics)

    def field(self, qualified: str) -> Field:
        ds, _, name = qualified.lower().partition(".")
        try:
            return self.datasets[ds].fields[name]
        except KeyError:
            raise KeyError(f"Unknown field '{qualified}'") from None

    def extension(self, vendor: str) -> dict:
        for ext in self.raw.get("nonportable_extensions", []) or []:
            if ext.get("vendor_name") == vendor:
                return ext.get("data") or {}
        return {}

    def dimensions(self, include_hidden: bool = False) -> list[Field]:
        return [f for ds in self.datasets.values() for f in ds.fields.values()
                if include_hidden or not f.hidden]

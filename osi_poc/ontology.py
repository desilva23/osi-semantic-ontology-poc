"""Turn the OSI semantic model into an RDF/OWL ontology (knowledge graph).

Mapping
-------
* each dataset          -> an owl:Class business concept (Customer, Order, ...)
* each field            -> an owl:DatatypeProperty of that concept
* each relationship     -> an owl:ObjectProperty with domain/range concepts
* rule-defined subsets  -> owl:Class rdfs:subClassOf a concept (TestCustomer, ReturnedOrder)
* each metric           -> an individual of osi:Metric, linked to the fields and
                           concepts it depends on and the subclasses it excludes
* synonyms              -> skos:altLabel, descriptions -> rdfs:comment
"""

from __future__ import annotations

import threading

from rdflib import RDF, RDFS, Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, SKOS, XSD

from .model import SemanticModel

OSI = Namespace("https://example.org/osi#")
DEFAULT_NS = "https://example.org/retail#"
# rdflib's SPARQL parser is not thread-safe (the web API serves requests in parallel), so every
# query on a graph goes through this lock.
_QUERY_LOCK = threading.RLock()


def _query(g: Graph, query: str, **bindings):
    with _QUERY_LOCK:
        return list(g.query(query, initBindings=bindings or None))


XSD_TYPES = {"String": XSD.string, "Integer": XSD.integer, "Decimal": XSD.decimal, "Float": XSD.double,
             "Boolean": XSD.boolean, "Date": XSD.date, "DateTime": XSD.dateTime}


def build_graph(model: SemanticModel) -> Graph:
    ext = model.extension("ONTOLOGY_POC")
    biz = Namespace(ext.get("namespace", DEFAULT_NS))
    concepts = {ds: ext.get("concepts", {}).get(ds, ds.title().replace("_", "")) for ds in model.datasets}

    g = Graph()
    g.bind("osi", OSI)
    g.bind("biz", biz)
    g.bind("skos", SKOS)
    g.bind("owl", OWL)

    for cls in ("SemanticModel", "Dataset", "Field", "TimeDimension", "Metric", "Relationship"):
        g.add((OSI[cls], RDF.type, OWL.Class))
    g.add((OSI.TimeDimension, RDFS.subClassOf, OSI.Field))

    model_node = biz[model.name]
    g.add((model_node, RDF.type, OSI.SemanticModel))
    g.add((model_node, RDFS.comment, Literal(model.description)))
    g.add((model_node, OSI.specVersion, Literal(model.version)))

    def labels(node: URIRef, pref: str, label: str, comment: str, synonyms: list[str]) -> None:
        g.add((node, SKOS.prefLabel, Literal(pref)))
        g.add((node, RDFS.label, Literal(label)))
        if comment:
            g.add((node, RDFS.comment, Literal(comment)))
        for s in synonyms:
            g.add((node, SKOS.altLabel, Literal(s)))

    field_nodes: dict[str, URIRef] = {}
    for ds in model.datasets.values():
        concept = biz[concepts[ds.name]]
        g.add((concept, RDF.type, OWL.Class))
        g.add((concept, RDF.type, OSI.Dataset))
        g.add((concept, OSI.inModel, model_node))
        g.add((concept, OSI.datasetName, Literal(ds.name)))
        g.add((concept, OSI.source, Literal(ds.source)))
        labels(concept, ds.name, concepts[ds.name], ds.description, ds.synonyms)
        for f in ds.fields.values():
            node = biz[f"{concepts[ds.name]}.{f.name}"]
            field_nodes[f.qualified] = node
            g.add((node, RDF.type, OWL.DatatypeProperty))
            g.add((node, RDF.type, OSI.TimeDimension if f.is_time else OSI.Field))
            g.add((node, RDFS.domain, concept))
            if f.datatype in XSD_TYPES:
                g.add((node, RDFS.range, XSD_TYPES[f.datatype]))
            g.add((node, OSI.qualifiedName, Literal(f.qualified)))
            g.add((node, OSI.expression, Literal(f.sql)))
            g.add((node, OSI.hidden, Literal(f.hidden)))
            labels(node, f.qualified, f.name.replace("_", " "), f.description, f.synonyms)

    for r in model.relationships:
        node = biz[r.name]
        g.add((node, RDF.type, OWL.ObjectProperty))
        g.add((node, RDF.type, OSI.Relationship))
        g.add((node, RDFS.domain, biz[concepts[r.from_ds]]))
        g.add((node, RDFS.range, biz[concepts[r.to_ds]]))
        g.add((node, OSI.cardinality, Literal(r.cardinality)))
        g.add((node, OSI.joinCondition, Literal(" AND ".join(
            f"{r.from_ds}.{a} = {r.to_ds}.{b}" for a, b in zip(r.from_columns, r.to_columns)))))
        if r.cardinality == "ManyToOne":
            g.add((node, RDF.type, OWL.FunctionalProperty))
        labels(node, r.name, r.name.replace("_", " "), "", [])

    for sub in ext.get("subclasses", []) or []:
        node = biz[sub["class"]]
        g.add((node, RDF.type, OWL.Class))
        g.add((node, RDFS.subClassOf, biz[sub["parent"]]))
        g.add((node, OSI.definedByRule, Literal(sub["rule"])))
        labels(node, sub["class"], sub["class"], f"{sub['parent']} where {sub['rule']}", [])

    exclusions = ext.get("metric_exclusions", {}) or {}
    for m in model.metrics.values():
        node = biz[m.name]
        g.add((node, RDF.type, OSI.Metric))
        g.add((node, OSI.inModel, model_node))
        g.add((node, OSI.expression, Literal(m.sql)))
        if m.direction:
            g.add((node, OSI.desiredDirection, Literal(m.direction)))
        labels(node, m.name, m.display_name, m.description, m.synonyms)
        for ds, fld in m.refs:
            g.add((node, OSI.dependsOnField, field_nodes[f"{ds}.{fld}"]))
            g.add((node, OSI.dependsOnConcept, biz[concepts[ds]]))
        for cls in exclusions.get(m.name, []):
            g.add((node, OSI.excludes, biz[cls]))
    return g


PREFIXES = """PREFIX osi: <https://example.org/osi#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
"""

SAMPLE_QUERIES = {
    "Which metrics depend on the Customer concept?": PREFIXES + """
SELECT ?metric ?label WHERE {
  ?m a osi:Metric ; skos:prefLabel ?metric ; rdfs:label ?label ;
     osi:dependsOnConcept ?c .
  ?c skos:prefLabel "customers" .
} ORDER BY ?metric""",
    "What does each metric exclude?": PREFIXES + """
SELECT ?metric (GROUP_CONCAT(?excluded; separator=", ") AS ?excludes) WHERE {
  ?m a osi:Metric ; skos:prefLabel ?metric ; osi:excludes ?x .
  ?x skos:prefLabel ?excluded .
} GROUP BY ?metric ORDER BY ?metric""",
    "Impact analysis: which metrics break if orders.status changes?": PREFIXES + """
SELECT DISTINCT ?metric WHERE {
  ?m a osi:Metric ; skos:prefLabel ?metric ; osi:dependsOnField ?f .
  ?f osi:qualifiedName ?name .
  FILTER(?name IN ("orders.status", "orders.recognized_amount", "orders.is_completed", "orders.is_returned"))
} ORDER BY ?metric""",
    "Business glossary: metrics and their synonyms": PREFIXES + """
SELECT ?metric ?label (GROUP_CONCAT(?syn; separator=", ") AS ?synonyms) WHERE {
  ?m a osi:Metric ; skos:prefLabel ?metric ; rdfs:label ?label .
  OPTIONAL { ?m skos:altLabel ?syn }
} GROUP BY ?metric ?label ORDER BY ?metric""",
    "Concept map: how business concepts relate": PREFIXES + """
SELECT ?from ?relationship ?to ?cardinality WHERE {
  ?r a osi:Relationship ; skos:prefLabel ?relationship ; rdfs:domain ?d ; rdfs:range ?rg ;
     osi:cardinality ?cardinality .
  ?d rdfs:label ?from . ?rg rdfs:label ?to .
}""",
    "Subclass hierarchy and defining rules": PREFIXES + """
SELECT ?class ?parent ?rule WHERE {
  ?c rdfs:subClassOf ?p ; osi:definedByRule ?rule ; rdfs:label ?class .
  ?p rdfs:label ?parent .
} ORDER BY ?parent ?class""",
}


def run_sparql(g: Graph, query: str) -> list[dict]:
    with _QUERY_LOCK:
        result = g.query(query)
        names = [str(v) for v in result.vars]
        rows = list(result)
    return [{n: (str(row[i]) if row[i] is not None else None) for i, n in enumerate(names)} for row in rows]


_GLOSSARY_QUERY = PREFIXES + """
SELECT DISTINCT ?kind ?name ?label ?matched ?comment WHERE {
  VALUES ?kind { osi:Metric osi:Field osi:TimeDimension osi:Dataset }
  ?node a ?kind ; skos:prefLabel ?name ; rdfs:label ?label .
  OPTIONAL { ?node rdfs:comment ?comment }
  { ?node skos:prefLabel ?matched } UNION { ?node rdfs:label ?matched } UNION { ?node skos:altLabel ?matched }
  FILTER(CONTAINS(LCASE(STR(?matched)), LCASE(STR(?term))))
  FILTER NOT EXISTS { ?node osi:hidden true }
}"""


def search_glossary(g: Graph, term: str, limit: int = 12) -> list[dict]:
    """Resolve a business term (or synonym) to metrics, fields and datasets in the ontology."""
    term = term.strip()
    candidates = [term] + [w for w in term.replace("_", " ").split() if len(w) > 3 and w != term]
    rank = {str(OSI.Metric): 0, str(OSI.TimeDimension): 1, str(OSI.Field): 1, str(OSI.Dataset): 2}
    hits: dict[str, dict] = {}
    for cand in candidates:
        for row in _query(g, _GLOSSARY_QUERY, term=Literal(cand)):
            kind = str(row.kind).rsplit("#", 1)[-1]
            exact = str(row.matched).lower() == cand.lower()
            entry = hits.setdefault(str(row.name), {
                "kind": kind, "name": str(row.name), "label": str(row.label),
                "description": str(row.comment or ""), "matched_on": [], "_score": 9})
            if str(row.matched) not in entry["matched_on"]:
                entry["matched_on"].append(str(row.matched))
            entry["_score"] = min(entry["_score"], rank.get(str(row.kind), 3) + (0 if exact else 0.5))
        if hits:
            break
    ordered = sorted(hits.values(), key=lambda h: (h["_score"], h["name"]))[:limit]
    for h in ordered:
        h.pop("_score")
    return ordered


def metric_exclusions(g: Graph, metric: str) -> list[dict]:
    q = PREFIXES + """
SELECT ?cls ?rule WHERE {
  ?m a osi:Metric ; skos:prefLabel ?name ; osi:excludes ?c .
  ?c skos:prefLabel ?cls . OPTIONAL { ?c osi:definedByRule ?rule }
}"""
    return [{"class": str(r.cls), "rule": str(r.rule or "")}
            for r in _query(g, q, name=Literal(metric))]

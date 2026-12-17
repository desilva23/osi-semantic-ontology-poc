"""Interactive graph of the semantic model / ontology using pyvis."""

from __future__ import annotations

from pyvis.network import Network

from .model import SemanticModel

COLORS = {"concept": "#2563eb", "metric": "#d97706", "field": "#64748b", "subclass": "#7c3aed"}


def ontology_html(model: SemanticModel, show_fields: bool = False, height: str = "620px") -> str:
    ext = model.extension("ONTOLOGY_POC")
    concepts = {ds: ext.get("concepts", {}).get(ds, ds.title()) for ds in model.datasets}
    net = Network(height=height, width="100%", directed=True, cdn_resources="in_line", bgcolor="#ffffff")
    net.set_options("""{
      "physics": {"solver": "forceAtlas2Based",
                  "forceAtlas2Based": {"gravitationalConstant": -160, "springLength": 150, "centralGravity": 0.015},
                  "stabilization": {"iterations": 400, "fit": true}},
      "edges": {"smooth": {"type": "continuous"}, "font": {"size": 11, "align": "middle"}},
      "interaction": {"hover": true, "navigationButtons": true}
    }""")

    for ds in model.datasets.values():
        net.add_node(f"c:{ds.name}", label=concepts[ds.name], shape="box", color=COLORS["concept"],
                     font={"color": "white", "size": 18}, title=f"{ds.description}\nsource: {ds.source}")
        if show_fields:
            for f in ds.fields.values():
                net.add_node(f"f:{f.qualified}", label=f.name, shape="dot", size=8, color=COLORS["field"],
                             title=f"{f.qualified} ({f.datatype})\n{f.description}")
                net.add_edge(f"c:{ds.name}", f"f:{f.qualified}", color="#cbd5e1", arrows="")

    for r in model.relationships:
        net.add_edge(f"c:{r.from_ds}", f"c:{r.to_ds}", label=r.name, color="#2563eb", width=2,
                     title=f"{r.cardinality}: " + ", ".join(
                         f"{r.from_ds}.{a} = {r.to_ds}.{b}" for a, b in zip(r.from_columns, r.to_columns)))

    reverse = {v: k for k, v in concepts.items()}
    for sub in ext.get("subclasses", []) or []:
        net.add_node(f"s:{sub['class']}", label=sub["class"], shape="box", color=COLORS["subclass"],
                     font={"color": "white"}, title=sub["rule"])
        net.add_edge(f"s:{sub['class']}", f"c:{reverse.get(sub['parent'], sub['parent'])}",
                     label="subClassOf", dashes=True, color="#7c3aed")

    exclusions = ext.get("metric_exclusions", {}) or {}
    for m in model.metrics.values():
        net.add_node(f"m:{m.name}", label=m.display_name, shape="ellipse", color=COLORS["metric"],
                     title=f"{m.description}\n\n{m.sql}")
        for ds in sorted({ds for ds, _ in m.refs}):
            net.add_edge(f"m:{m.name}", f"c:{ds}", title="dependsOn", color="#f59e0b", arrows="to")
        for cls in exclusions.get(m.name, []):
            net.add_edge(f"m:{m.name}", f"s:{cls}", title="excludes", color="#f87171", dashes=True)
    html = net.generate_html(notebook=False)
    # Streamlit renders hidden tabs at zero width, so refit whenever the frame gets a real size.
    fit = ("<script>network.once('stabilizationIterationsDone', function () {"
           " network.setOptions({physics: false}); network.fit(); });"
           " new ResizeObserver(function () { network.redraw(); network.fit(); })"
           ".observe(document.getElementById('mynetwork'));</script>")
    return html.replace("</body>", fit + "</body>")

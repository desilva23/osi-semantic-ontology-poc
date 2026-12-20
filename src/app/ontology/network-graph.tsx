"use client";

import { useEffect, useRef } from "react";
import type { ModelView, OntologyView } from "@/lib/types";

/* The free-form ontology network: every metric, concept, subset (and optionally every
   column) in one force-directed web, all connections drawn, drag to rearrange, hover for
   details. Colours follow the network the presenter asked for: orange metrics, blue
   concepts, purple rule-defined subsets. */
const C = {
  metric: { background: "#cf7a2d", border: "#a45a1a", font: "#1f1f1f" },
  concept: { background: "#2f5fe3", border: "#1d3fb0", font: "#ffffff" },
  subset: { background: "#7a3fe0", border: "#5527ad", font: "#ffffff" },
  column: { background: "#f3f6fb", border: "#9aa6b6", font: "#2b3240" },
  reads: "#e8a33d",
  excludes: "#e57373",
  kindOf: "#7a3fe0",
  join: "#2f5fe3",
  hasColumn: "#b9c3d1",
};

function tip(title: string, kind: string, rows: (string | [string, string] | null)[]) {
  const el = document.createElement("div");
  el.className = "osi-net-tip";
  const k = document.createElement("p");
  k.className = "osi-net-tip-kind";
  k.textContent = kind;
  const t = document.createElement("p");
  t.className = "osi-net-tip-title";
  t.textContent = title;
  el.append(k, t);
  for (const r of rows) {
    if (!r) continue;
    const p = document.createElement("p");
    if (Array.isArray(r)) {
      const b = document.createElement("span");
      b.className = "osi-net-tip-label";
      b.textContent = `${r[0]} `;
      p.append(b, document.createTextNode(r[1]));
    } else {
      p.textContent = r;
    }
    el.append(p);
  }
  return el;
}

export function NetworkGraph({ onto, model, columns }: { onto: OntologyView; model: ModelView; columns: boolean }) {
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let destroyed = false;
    let network: { destroy: () => void } | null = null;

    (async () => {
      const { Network, DataSet } = await import("vis-network/standalone");
      if (destroyed || !box.current) return;

      const metricInfo = new Map(model.metrics.map((m) => [m.name, m]));
      const datasets = new Map(model.datasets.map((d) => [d.name, d]));
      const fk = new Map<string, string>();
      for (const r of model.relationships) for (const on of r.on) { const [a, b] = on.split(" = "); fk.set(a, b); }

      const nodes: Record<string, unknown>[] = [];
      const edges: Record<string, unknown>[] = [];
      for (const n of onto.nodes) {
        if (n.kind === "metric") {
          const m = metricInfo.get(n.metric ?? "");
          nodes.push({ id: n.id, label: n.label, shape: "ellipse", color: { background: C.metric.background, border: C.metric.border, highlight: { background: "#e0913f", border: C.metric.border }, hover: { background: "#e0913f", border: C.metric.border } },
            font: { color: C.metric.font, size: 18, face: "Inter, sans-serif" }, borderWidth: 1.5,
            title: tip(n.label, `Metric · ${n.metric}`, [n.description ?? "", ["Formula", n.expression ?? ""],
              m?.excludes.length ? ["Leaves out", m.excludes.join(", ")] : null,
              ["Reads", [...new Set(m?.refs ?? [])].join(", ")], n.synonyms?.length ? ["Also called", n.synonyms.join(", ")] : null]) });
        } else if (n.kind === "concept") {
          const ds = datasets.get(n.dataset ?? "");
          nodes.push({ id: n.id, label: n.label, shape: "box", margin: { top: 10, bottom: 10, left: 14, right: 14 },
            color: { background: C.concept.background, border: C.concept.border, highlight: { background: "#4a76ee", border: C.concept.border }, hover: { background: "#4a76ee", border: C.concept.border } },
            font: { color: C.concept.font, size: 26, face: "Inter, sans-serif" }, borderWidth: 1.5, shapeProperties: { borderRadius: 6 }, mass: 2,
            title: tip(n.label, `Business concept · table ${n.dataset}`, [n.description ?? "", ["Source", ds?.source ?? ""],
              ["Primary key", ds?.primary_key.join(", ") ?? ""], ["Columns", `${ds?.fields.length ?? 0}`],
              n.synonyms?.length ? ["Also called", n.synonyms.join(", ")] : null]) });
          if (columns && ds)
            for (const f of ds.fields) {
              const id = `f:${ds.name}.${f.name}`;
              const roles = [ds.primary_key.includes(f.name) ? "primary key" : null,
                fk.get(`${ds.name}.${f.name}`) ? `joins to ${fk.get(`${ds.name}.${f.name}`)}` : null,
                f.is_time ? "time dimension" : null, f.hidden ? "used only inside formulas" : null].filter(Boolean).join(" · ");
              nodes.push({ id, label: `${f.name}\n${f.datatype ?? ""}`, shape: "box", margin: { top: 4, bottom: 4, left: 8, right: 8 },
                color: { background: C.column.background, border: C.column.border, highlight: { background: "#e2e9f5", border: C.join }, hover: { background: "#e2e9f5", border: C.join } },
                font: { color: C.column.font, size: 13, face: "JetBrains Mono, monospace", multi: false }, borderWidth: 1, shapeProperties: { borderRadius: 3, borderDashes: f.hidden ? [4, 3] : false },
                title: tip(`${ds.name}.${f.name}`, `Column · ${f.datatype ?? "untyped"}`, [f.description, roles ? ["Role", roles] : null,
                  f.expression !== f.name ? ["Expression", f.expression] : null, f.synonyms.length ? ["Also called", f.synonyms.join(", ")] : null]) });
              edges.push({ from: n.id, to: id, color: { color: C.hasColumn, opacity: 0.9 }, width: 1, length: 70, arrows: "" });
            }
        } else {
          nodes.push({ id: n.id, label: n.label, shape: "box", margin: { top: 6, bottom: 6, left: 10, right: 10 },
            color: { background: C.subset.background, border: C.subset.border, highlight: { background: "#9061ee", border: C.subset.border }, hover: { background: "#9061ee", border: C.subset.border } },
            font: { color: C.subset.font, size: 18, face: "Inter, sans-serif" }, borderWidth: 1.5, shapeProperties: { borderRadius: 6 },
            title: tip(n.label, `Subset of ${n.parent}`, [["Rule", n.rule ?? ""]]) });
        }
      }

      const label = (id: string) => onto.nodes.find((n) => n.id === id)?.label ?? id;
      for (const e of onto.edges) {
        if (e.kind === "relationship") {
          const rel = model.relationships.find((r) => r.name === e.label);
          // With columns shown, joins run between the key columns themselves.
          if (columns && rel)
            for (const on of rel.on) {
              const [a, b] = on.split(" = ");
              edges.push({ from: `f:${a}`, to: `f:${b}`, label: e.label, color: { color: C.join }, width: 2.5, arrows: "to",
                font: { size: 14, strokeWidth: 4, strokeColor: "#ffffff", color: "#1d3fb0" }, title: tip(e.label, "Join", [on, "many to one"]) });
            }
          else
            edges.push({ from: e.source, to: e.target, label: e.label, color: { color: C.join }, width: 3, arrows: "to",
              font: { size: 15, strokeWidth: 4, strokeColor: "#ffffff", color: "#1d3fb0" },
              title: tip(e.label, "Join", [...(rel?.on ?? []), "many to one"]) });
        } else if (e.kind === "subClassOf") {
          edges.push({ from: e.source, to: e.target, label: "subClassOf", dashes: true, color: { color: C.kindOf }, width: 1.5, arrows: "to",
            font: { size: 14, strokeWidth: 4, strokeColor: "#ffffff", color: "#3b2a66" },
            title: tip(`${label(e.source)} is a kind of ${label(e.target)}`, "subClassOf", [onto.nodes.find((n) => n.id === e.source)?.rule ?? ""]) });
        } else if (e.kind === "excludes") {
          edges.push({ from: e.source, to: e.target, dashes: true, color: { color: C.excludes }, width: 1.5, arrows: "to",
            title: tip(`${label(e.source)} leaves out ${label(e.target)}`, "excludes", [onto.nodes.find((n) => n.id === e.target)?.rule ?? ""]) });
        } else if (!columns) {
          edges.push({ from: e.source, to: e.target, color: { color: C.reads }, width: 1.5, arrows: "to",
            title: tip(`${label(e.source)} depends on ${label(e.target)}`, "dependsOn", []) });
        }
      }
      if (columns)
        for (const n of onto.nodes.filter((x) => x.kind === "metric"))
          for (const ref of new Set(metricInfo.get(n.metric ?? "")?.refs ?? []))
            edges.push({ from: n.id, to: `f:${ref}`, color: { color: C.reads }, width: 1.5, arrows: "to",
              title: tip(`${n.label} reads ${ref}`, "dependsOn", []) });

      const net = new Network(box.current, { nodes: new DataSet(nodes as never[]), edges: new DataSet(edges as never[]) }, {
        autoResize: true,
        interaction: { hover: true, tooltipDelay: 120, navigationButtons: false, keyboard: true, multiselect: false },
        edges: { smooth: { enabled: true, type: "dynamic", roundness: 0.5 }, selectionWidth: 2, hoverWidth: 1.5,
          arrows: { to: { scaleFactor: 0.8 } } },
        nodes: { shadow: false },
        physics: {
          solver: "barnesHut",
          barnesHut: { gravitationalConstant: columns ? -3500 : -6000, centralGravity: columns ? 0.6 : 0.25, springLength: columns ? 140 : 230, springConstant: 0.03, damping: 0.25, avoidOverlap: columns ? 0.5 : 0.25 },
          stabilization: { iterations: 400, fit: true },
        },
      });
      network = net;
      net.once("stabilizationIterationsDone", () => net.fit({ animation: false }));
    })();

    return () => { destroyed = true; network?.destroy(); };
  }, [onto, model, columns]);

  return <div ref={box} className="h-full w-full bg-paper" aria-label="Ontology network graph" role="img" />;
}

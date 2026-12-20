"use client";

import "@xyflow/react/dist/style.css";
import {
  Background, BackgroundVariant, Controls, Handle, MarkerType, Position, ReactFlow,
  useNodesInitialized, useReactFlow, type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import { KeyRound, Link2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Switch } from "@/components/ui";
import type { GraphNode, ModelField, ModelView, OntologyView } from "@/lib/types";
import { NetworkGraph } from "./network-graph";

/* ------------------------------------------------------------------ layout */
const FIELD_H = 30;
const HEAD_H = 56;
const PAD = 10;
const TABLE_W = 260;
const COL_METRIC = 0;
const COL_A = 400; // customers, orders
const COL_B = 760; // products, fx_rates (what orders join to)
const COL_C = 1120; // rule-defined subsets

type Info =
  | { kind: "metric"; node: GraphNode; refs: string[]; excludes: string[] }
  | { kind: "concept"; node: GraphNode; source: string; primaryKey: string[] }
  | { kind: "field"; field: ModelField; roles: string[] }
  | { kind: "subclass"; node: GraphNode }
  | { kind: "edge"; title: string; lines: string[] };

type NodeData = { info: Info; dim: boolean; on: boolean; height?: number; columns?: boolean };

const handle = "!h-2 !w-2 !min-w-0 !border-0 !bg-transparent";
function Handles() {
  return (
    <>
      <Handle id="l" type="target" position={Position.Left} className={handle} />
      <Handle id="l" type="source" position={Position.Left} className={handle} />
      <Handle id="r" type="source" position={Position.Right} className={handle} />
      <Handle id="r" type="target" position={Position.Right} className={handle} />
      <Handle id="t" type="target" position={Position.Top} className={handle} />
      <Handle id="b" type="source" position={Position.Bottom} className={handle} />
      <Handle id="t" type="source" position={Position.Top} className={handle} />
      <Handle id="b" type="target" position={Position.Bottom} className={handle} />
    </>
  );
}

const fade = (d: NodeData) => `transition-opacity duration-300 ${d.dim ? "opacity-25" : ""}`;

function TableNode({ data }: NodeProps<Node<NodeData>>) {
  const info = data.info as Extract<Info, { kind: "concept" }>;
  return (
    <div className={`h-full w-full border-2 border-blue ${data.on ? "bg-blue-tint" : "bg-paper"} ${fade(data)}`}>
      <Handles />
      <div className={`flex h-[56px] flex-col justify-center px-3 ${data.columns ? "border-b border-blue" : ""} ${data.on ? "bg-blue text-white" : ""}`}>
        <p className="font-display text-[1.25rem] font-semibold uppercase leading-none">{info.node.label}</p>
        <p className={`mt-1 font-mono text-[0.8125rem] ${data.on ? "text-white/85" : "text-ink-3"}`}>table {info.node.dataset}</p>
      </div>
    </div>
  );
}

function FieldNode({ data }: NodeProps<Node<NodeData>>) {
  const info = data.info as Extract<Info, { kind: "field" }>;
  const f = info.field;
  const pk = info.roles.includes("primary key");
  const fk = info.roles.some((r) => r.startsWith("joins to"));
  return (
    <div className={`flex h-[28px] w-[240px] items-center gap-2 border px-2 ${data.on ? "border-blue bg-blue-wash" : "border-grid bg-paper"} ${f.hidden ? "border-dashed" : ""} ${fade(data)}`}>
      <Handles />
      {pk ? <KeyRound className="h-3.5 w-3.5 shrink-0 text-blue" aria-label="primary key" />
        : fk ? <Link2 className="h-3.5 w-3.5 shrink-0 text-blue" aria-label="foreign key" />
        : <span className="h-1.5 w-1.5 shrink-0 bg-ink-3" aria-hidden />}
      <span className={`min-w-0 flex-1 truncate font-mono text-[0.8125rem] ${f.hidden ? "text-ink-3" : "text-ink"}`}>{f.name}</span>
      <span className="shrink-0 text-[0.75rem] text-ink-3">{f.datatype}</span>
    </div>
  );
}

function MetricNode({ data }: NodeProps<Node<NodeData>>) {
  const info = data.info as Extract<Info, { kind: "metric" }>;
  return (
    <div className={`w-[250px] border px-3 py-2 ${data.on ? "border-blue bg-blue-tint ring-2 ring-blue" : "border-ink bg-paper"} ${fade(data)}`}>
      <Handles />
      <p className="text-[1rem] font-semibold leading-tight text-ink">{info.node.label}</p>
      <p className="font-mono text-[0.875rem] text-blue-ink">{info.node.metric}</p>
    </div>
  );
}

function SubclassNode({ data }: NodeProps<Node<NodeData>>) {
  const info = data.info as Extract<Info, { kind: "subclass" }>;
  return (
    <div className={`w-[230px] border border-dashed px-3 py-2 ${data.on ? "border-wrong bg-wrong-tint" : "border-ink-3 bg-paper"} ${fade(data)}`}>
      <Handles />
      <p className="text-[1rem] font-semibold leading-tight text-ink">{info.node.label}</p>
      <p className="truncate font-mono text-[0.8125rem] text-ink-3">{info.node.rule}</p>
    </div>
  );
}

const nodeTypes = { table: TableNode, field: FieldNode, metric: MetricNode, subclass: SubclassNode };

function AutoFit() {
  const flow = useReactFlow();
  const ready = useNodesInitialized();
  useEffect(() => {
    if (ready) void flow.fitView({ padding: 48 }); // React Flow 13: padding in pixels
  }, [ready, flow]);
  return null;
}

/* ------------------------------------------------------------------ build */
function buildGraph(onto: OntologyView, model: ModelView, columns: boolean, selected: string | null) {
  const byId = new Map(onto.nodes.map((n) => [n.id, n]));
  const datasets = new Map(model.datasets.map((d) => [d.name, d]));
  const metricInfo = new Map(model.metrics.map((m) => [m.name, m]));

  // Which column of which table joins to what.
  const fkTarget = new Map<string, string>();
  for (const r of model.relationships)
    for (const on of r.on) {
      const [left, right] = on.split(" = ");
      fkTarget.set(left, right);
    }
  const rolesOf = (ds: string, f: ModelField) => {
    const roles: string[] = [];
    if (datasets.get(ds)?.primary_key.includes(f.name)) roles.push("primary key");
    const to = fkTarget.get(`${ds}.${f.name}`);
    if (to) roles.push(`joins to ${to}`);
    if (f.is_time) roles.push("time dimension");
    if (f.hidden) roles.push("hidden (used inside formulas only)");
    return roles;
  };

  const tableH = (ds: string) => (columns ? HEAD_H + PAD + (datasets.get(ds)?.fields.length ?? 0) * FIELD_H + PAD : HEAD_H);
  const pos: Record<string, { x: number; y: number }> = {};
  const metrics = onto.nodes.filter((n) => n.kind === "metric");
  if (columns) {
    const ordersY = tableH("customers") + 80;
    const productsY = ordersY + 60;
    Object.assign(pos, {
      "c:customers": { x: COL_A, y: 0 }, "c:orders": { x: COL_A, y: ordersY },
      "c:products": { x: COL_B, y: productsY }, "c:fx_rates": { x: COL_B, y: productsY + tableH("products") + 60 },
      "s:TestCustomer": { x: COL_C, y: 0 }, "s:CompletedOrder": { x: COL_C, y: ordersY - 40 },
      "s:ReturnedOrder": { x: COL_C, y: ordersY + 56 }, "s:CancelledOrder": { x: COL_C, y: ordersY + 152 },
    });
    metrics.forEach((m, i) => { pos[m.id] = { x: COL_METRIC, y: 20 + i * 108 }; });
  } else {
    Object.assign(pos, {
      "c:customers": { x: 470, y: 10 }, "c:orders": { x: 470, y: 250 },
      "c:products": { x: 330, y: 540 }, "c:fx_rates": { x: 640, y: 540 },
      "s:TestCustomer": { x: 980, y: 10 }, "s:CompletedOrder": { x: 980, y: 240 },
      "s:ReturnedOrder": { x: 980, y: 350 }, "s:CancelledOrder": { x: 980, y: 460 },
    });
    metrics.forEach((m, i) => { pos[m.id] = { x: 0, y: i * 88 }; });
  }

  type E = Edge & { data: { info: Info; kind: string } };
  const edges: E[] = [];
  const fieldId = (q: string) => `f:${q}`;
  const conceptOf = (q: string) => `c:${q.split(".")[0]}`;

  for (const r of model.relationships) {
    const lines = [`${r.from} → ${r.to}, ${r.cardinality === "ManyToOne" ? "many to one" : r.cardinality}`, ...r.on];
    if (columns) {
      for (const on of r.on) {
        const [left, right] = on.split(" = ");
        const sameColumn = (pos[conceptOf(left)]?.x ?? 0) === (pos[conceptOf(right)]?.x ?? 1);
        edges.push({ id: `rel:${on}`, source: fieldId(left), target: fieldId(right), type: "smoothstep",
          sourceHandle: sameColumn ? "l" : "r", targetHandle: "l", label: r.name,
          data: { kind: "relationship", info: { kind: "edge", title: `Relationship: ${r.name}`, lines } } });
      }
    } else {
      const up = r.to === "customers";
      edges.push({ id: `rel:${r.name}`, source: `c:${r.from}`, target: `c:${r.to}`, type: "straight",
        sourceHandle: up ? "t" : "b", targetHandle: up ? "b" : "t", label: r.name,
        data: { kind: "relationship", info: { kind: "edge", title: `Relationship: ${r.name}`, lines } } });
    }
  }
  for (const e of onto.edges) {
    if (e.kind === "subClassOf") {
      const sub = byId.get(e.source);
      // With columns shown, enter tables from the top so the line clears the tables in between.
      edges.push({ id: e.id, source: e.source, target: e.target, sourceHandle: "l", targetHandle: columns ? "t" : "r",
        type: columns ? "smoothstep" : "default",
        data: { kind: "subClassOf", info: { kind: "edge", title: `${sub?.label} is a kind of ${byId.get(e.target)?.label}`, lines: [sub?.rule ?? ""] } } });
    } else if (e.kind === "excludes") {
      edges.push({ id: e.id, source: e.source, target: e.target, sourceHandle: "r", targetHandle: "l",
        data: { kind: "excludes", info: { kind: "edge", title: `${byId.get(e.source)?.label} leaves out ${byId.get(e.target)?.label}`, lines: [byId.get(e.target)?.rule ?? ""] } } });
    }
  }
  for (const m of metrics) {
    const refs = metricInfo.get(m.metric ?? "")?.refs ?? [];
    const targets = columns ? [...new Set(refs)].map(fieldId) : [...new Set(refs.map(conceptOf))];
    for (const t of targets)
      edges.push({ id: `dep:${m.id}:${t}`, source: m.id, target: t, sourceHandle: "r", targetHandle: "l",
        data: { kind: "dependsOn", info: { kind: "edge", title: `${m.label} reads ${t.slice(2)}`, lines: [] } } });
  }

  // Selection: light up the chosen node, its neighbours, and (for tables) its columns.
  const related = new Set<string>();
  if (selected) {
    related.add(selected);
    const parentOf = (id: string) => (id.startsWith("f:") ? conceptOf(id.slice(2)) : null);
    for (const e of edges) {
      const touches = [e.source, e.target].some((id) => id === selected || parentOf(id) === selected);
      if (touches) [e.source, e.target].forEach((id) => { related.add(id); const p = parentOf(id); if (p) related.add(p); });
    }
  }
  const dimmed = (id: string) => Boolean(selected) && !related.has(id);

  const nodes: Node<NodeData>[] = [];
  for (const n of onto.nodes) {
    if (n.kind === "concept") {
      const ds = datasets.get(n.dataset ?? "")!;
      nodes.push({ id: n.id, type: "table", position: pos[n.id] ?? { x: 0, y: 0 },
        style: { width: TABLE_W, height: tableH(ds.name) },
        data: { info: { kind: "concept", node: n, source: ds.source, primaryKey: ds.primary_key }, on: n.id === selected, dim: dimmed(n.id), columns } });
      if (columns)
        ds.fields.forEach((f, i) => {
          const id = fieldId(`${ds.name}.${f.name}`);
          nodes.push({ id, type: "field", parentId: n.id, extent: "parent", position: { x: PAD, y: HEAD_H + PAD + i * FIELD_H },
            data: { info: { kind: "field", field: f, roles: rolesOf(ds.name, f) }, on: id === selected || (selected === n.id), dim: dimmed(id) && dimmed(n.id) } });
        });
    } else if (n.kind === "metric") {
      const m = metricInfo.get(n.metric ?? "");
      nodes.push({ id: n.id, type: "metric", position: pos[n.id],
        data: { info: { kind: "metric", node: n, refs: m?.refs ?? [], excludes: m?.excludes ?? [] }, on: n.id === selected, dim: dimmed(n.id) } });
    } else {
      nodes.push({ id: n.id, type: "subclass", position: pos[n.id] ?? { x: COL_B, y: 0 },
        data: { info: { kind: "subclass", node: n }, on: n.id === selected, dim: dimmed(n.id) } });
    }
  }

  const styled: Edge[] = edges.map((e) => {
    const on = Boolean(selected) && related.has(e.source) && related.has(e.target);
    const faded = Boolean(selected) && !on;
    const k = e.data.kind;
    const stroke = k === "relationship" ? "var(--blue)" : k === "excludes" ? "var(--wrong)" : k === "subClassOf" ? "var(--ink-3)" : on ? "var(--blue)" : "var(--grid-strong)";
    return {
      ...e,
      hidden: k === "excludes" && !on,
      animated: on && k === "dependsOn",
      label: k === "relationship" || (k === "excludes" && on) ? e.label ?? "leaves out" : undefined,
      labelStyle: { fontSize: 14, fill: k === "excludes" ? "var(--wrong)" : "var(--blue-ink)" },
      labelBgStyle: { fill: "var(--paper)" },
      markerEnd: k === "relationship" ? { type: MarkerType.ArrowClosed, color: "#0057ff" } : k === "subClassOf" ? { type: MarkerType.Arrow, color: "#5a6270" } : undefined,
      style: { stroke, strokeWidth: on || k === "relationship" ? 2 : 1, opacity: faded ? 0.2 : 1,
        strokeDasharray: k === "excludes" ? "6 4" : k === "subClassOf" ? "5 4" : k === "dependsOn" ? "3 3" : undefined },
      interactionWidth: 16,
    };
  });
  return { nodes, edges: styled };
}

/* ------------------------------------------------------------------ tooltip */
function Tooltip({ info, x, y }: { info: Info; x: number; y: number }) {
  const left = Math.min(x + 18, typeof window !== "undefined" ? window.innerWidth - 380 : x);
  const top = Math.min(y + 18, typeof window !== "undefined" ? window.innerHeight - 260 : y);
  let title = "", kind = "", body: React.ReactNode = null;
  if (info.kind === "metric") {
    title = info.node.label; kind = `Metric · ${info.node.metric}`;
    body = (<>
      <p>{info.node.description}</p>
      <p className="mt-2 font-mono text-[0.75rem] leading-snug text-ink">{info.node.expression}</p>
      {info.excludes.length > 0 && <p className="mt-2"><span className="text-wrong">Leaves out</span> {info.excludes.join(", ")}</p>}
      <p className="mt-1"><span className="text-blue-ink">Reads</span> {[...new Set(info.refs)].join(", ")}</p>
      {!!info.node.synonyms?.length && <p className="mt-1"><span className="text-ink-3">Also called</span> {info.node.synonyms.join(", ")}</p>}
    </>);
  } else if (info.kind === "concept") {
    title = info.node.label; kind = `Business concept · table ${info.node.dataset}`;
    body = (<>
      <p>{info.node.description}</p>
      <p className="mt-2 font-mono text-[0.75rem]">source {info.source}</p>
      <p className="mt-1"><span className="text-ink-3">Primary key</span> {info.primaryKey.join(", ")}</p>
      {!!info.node.synonyms?.length && <p className="mt-1"><span className="text-ink-3">Also called</span> {info.node.synonyms.join(", ")}</p>}
    </>);
  } else if (info.kind === "field") {
    const f = info.field;
    title = f.qualified; kind = `Column · ${f.datatype ?? "untyped"}`;
    body = (<>
      <p>{f.description}</p>
      {info.roles.length > 0 && <p className="mt-2 text-blue-ink">{info.roles.join(" · ")}</p>}
      {f.expression !== f.name && <p className="mt-2 font-mono text-[0.75rem]">= {f.expression}</p>}
      {f.synonyms.length > 0 && <p className="mt-1"><span className="text-ink-3">Also called</span> {f.synonyms.join(", ")}</p>}
    </>);
  } else if (info.kind === "subclass") {
    title = info.node.label; kind = `Subset of ${info.node.parent}`;
    body = <p className="font-mono text-[0.8125rem]">{info.node.rule}</p>;
  } else {
    title = info.title; kind = "Connection";
    body = info.lines.filter(Boolean).map((l) => <p key={l} className="font-mono text-[0.8125rem]">{l}</p>);
  }
  return (
    <div role="tooltip" className="pointer-events-none fixed z-[90] w-[360px] border-2 border-blue bg-paper px-4 py-3 text-[0.875rem] leading-snug text-ink-2"
      style={{ left, top }}>
      <p className="text-[0.75rem] uppercase tracking-[0.1em] text-ink-3">{kind}</p>
      <p className="mb-1.5 font-display text-[1.25rem] font-semibold text-ink">{title}</p>
      {body}
    </div>
  );
}

/* ------------------------------------------------------------------ overlay */
export function FullGraph({ onto, model, onClose }: { onto: OntologyView; model: ModelView; onClose: () => void }) {
  const [view, setView] = useState<"network" | "structured">("network");
  const [columns, setColumns] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [hover, setHover] = useState<{ info: Info; x: number; y: number } | null>(null);
  const { nodes, edges } = useMemo(() => buildGraph(onto, model, columns, selected), [onto, model, columns, selected]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", onKey); document.body.style.overflow = ""; };
  }, [onClose]);

  const fields = model.datasets.reduce((n, d) => n + d.fields.length, 0);
  return (
    <div role="dialog" aria-modal="true" aria-label="Full ontology graph" className="fixed inset-0 z-[80] flex flex-col bg-paper">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b-2 border-blue px-5 py-3">
        <h2 className="font-display text-[1.5rem] font-semibold uppercase">Full ontology graph</h2>
        <p className="text-[0.875rem] text-ink-3">
          {onto.nodes.filter((n) => n.kind === "metric").length} metrics · {model.datasets.length} tables
          {columns ? ` · ${fields} columns` : ""}{view === "structured" ? " · click to trace connections" : ""}
        </p>
        <div className="ml-auto flex items-center gap-5">
          <div role="tablist" aria-label="Graph view" className="flex border border-blue">
            {([["network", "Network"], ["structured", "Structured"]] as const).map(([k, l]) => (
              <button key={k} role="tab" aria-selected={view === k} onClick={() => { setView(k); setSelected(null); setHover(null); }}
                className={`px-3 py-1.5 text-[0.875rem] font-medium ${view === k ? "bg-blue text-white" : "text-ink-2 hover:text-blue"}`}>{l}</button>
            ))}
          </div>
          <Switch checked={columns} onChange={(v) => { setColumns(v); setSelected(null); }} label="Show columns" />
          <button type="button" onClick={onClose} className="inline-flex h-9 items-center gap-2 border border-ink-3 px-3 text-[0.875rem] text-ink hover:border-blue hover:text-blue">
            <X className="h-4 w-4" aria-hidden /> Close <span className="text-ink-3">Esc</span>
          </button>
        </div>
      </header>
      {view === "network" ? (
      <div className="flex flex-wrap gap-x-5 gap-y-1 border-b border-grid bg-surface px-5 py-2 text-[0.8125rem] text-ink-2">
        <span><span className="mr-1.5 inline-block h-3 w-5 rounded-full bg-[#cf7a2d] align-middle" />metric</span>
        <span><span className="mr-1.5 inline-block h-3 w-5 rounded-[3px] bg-[#2f5fe3] align-middle" />business concept</span>
        <span><span className="mr-1.5 inline-block h-3 w-5 rounded-[3px] bg-[#7a3fe0] align-middle" />subset defined by a rule</span>
        <span><span className="mr-1.5 inline-block h-0.5 w-5 bg-[#e8a33d] align-middle" />metric reads</span>
        <span><span className="mr-1.5 inline-block w-5 border-t-2 border-dashed border-[#e57373] align-middle" />leaves out</span>
        <span><span className="mr-1.5 inline-block w-5 border-t-2 border-dashed border-[#7a3fe0] align-middle" />is a kind of</span>
        <span><span className="mr-1.5 inline-block h-0.5 w-5 bg-[#2f5fe3] align-middle" />join</span>
        <span className="text-ink-3">drag nodes to rearrange · scroll to zoom · hover for details</span>
      </div>
      ) : (
      <div className="flex flex-wrap gap-x-5 gap-y-1 border-b border-grid bg-surface px-5 py-2 text-[0.8125rem] text-ink-2">
        <span><span className="mr-1.5 inline-block h-0.5 w-5 bg-blue align-middle" />join (many → one)</span>
        <span><span className="mr-1.5 inline-block w-5 border-t border-dashed border-ink-3 align-middle" />is a kind of</span>
        <span><span className="mr-1.5 inline-block w-5 border-t border-dotted border-blue align-middle" />metric reads</span>
        <span><span className="mr-1.5 inline-block w-5 border-t border-dashed border-wrong align-middle" />leaves out (shown when a metric is selected)</span>
        {columns && <span className="inline-flex items-center gap-1"><KeyRound className="h-3.5 w-3.5 text-blue" aria-hidden /> primary key · <Link2 className="h-3.5 w-3.5 text-blue" aria-hidden /> joins to another table · dashed column: used only inside formulas</span>}
      </div>
      )}
      <div className="min-h-0 flex-1">
        {view === "network" ? <NetworkGraph onto={onto} model={model} columns={columns} /> : (
        <ReactFlow
          key={columns ? "columns" : "core"}
          nodes={nodes} edges={edges} nodeTypes={nodeTypes} forceColorMode="light" fitView fitViewOptions={{ padding: 48 }}
          nodesDraggable={false} nodesConnectable={false} proOptions={{ hideAttribution: true }}
          minZoom={0.3} maxZoom={2}
          onNodeClick={(_, n) => setSelected((s) => (s === n.id ? null : n.id))}
          onPaneClick={() => setSelected(null)}
          onNodeMouseEnter={(e, n) => setHover({ info: n.data.info, x: e.clientX, y: e.clientY })}
          onNodeMouseMove={(e, n) => setHover({ info: n.data.info, x: e.clientX, y: e.clientY })}
          onNodeMouseLeave={() => setHover(null)}
          onEdgeMouseEnter={(e, ed) => setHover({ info: (ed.data as { info: Info }).info, x: e.clientX, y: e.clientY })}
          onEdgeMouseMove={(e, ed) => setHover({ info: (ed.data as { info: Info }).info, x: e.clientX, y: e.clientY })}
          onEdgeMouseLeave={() => setHover(null)}
        >
          <Background variant={BackgroundVariant.Dots} gap={16} size={1} color="#d3dcea" />
          <Controls showInteractive={false} position="bottom-right" />
          <AutoFit />
        </ReactFlow>
        )}
      </div>
      {hover && view === "structured" && <Tooltip {...hover} />}
    </div>
  );
}

"use client";

import "@xyflow/react/dist/style.css";
import {
  Background, BackgroundVariant, Controls, Handle, MarkerType, Position, ReactFlow,
  type Edge, type Node, type NodeProps, useNodesInitialized, useReactFlow,
} from "@xyflow/react";
import { Maximize2, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { CodeView } from "@/components/code";
import { NextSheet } from "@/components/shell";
import { Button, Chip, ErrorNote, Loading, Panel, SheetHeader, inputClass } from "@/components/ui";
import { getJSON, postJSON, useApi } from "@/lib/api";
import type { GraphNode, ModelView, OntologyView, Row } from "@/lib/types";
import { FullGraph } from "./full-graph";

/* Fixed layout: metrics on the left, business concepts in the middle, rule-defined
   subclasses on the right. Deterministic, so the graph reads the same every demo. */
const CONCEPT_POS: Record<string, { x: number; y: number }> = {
  "c:customers": { x: 380, y: 10 }, "c:orders": { x: 380, y: 250 },
  "c:products": { x: 300, y: 540 }, "c:fx_rates": { x: 560, y: 540 },
};
const SUB_ORDER = ["s:TestCustomer", "s:CompletedOrder", "s:ReturnedOrder", "s:CancelledOrder"];

type Data = { node: GraphNode; dim: boolean; on: boolean };
const hidden = "!h-2 !w-2 !min-w-0 !border-0 !bg-transparent";

function Handles() {
  return (
    <>
      <Handle id="l" type="target" position={Position.Left} className={hidden} />
      <Handle id="l" type="source" position={Position.Left} className={hidden} />
      <Handle id="r" type="source" position={Position.Right} className={hidden} />
      <Handle id="r" type="target" position={Position.Right} className={hidden} />
      <Handle id="t" type="target" position={Position.Top} className={hidden} />
      <Handle id="b" type="source" position={Position.Bottom} className={hidden} />
      <Handle id="t" type="source" position={Position.Top} className={hidden} />
      <Handle id="b" type="target" position={Position.Bottom} className={hidden} />
    </>
  );
}

function ConceptNode({ data }: NodeProps<Node<Data>>) {
  return (
    <div className={`w-[180px] border-2 px-3 py-2.5 transition-opacity duration-300 ${data.on ? "border-blue bg-blue text-white" : "border-blue bg-paper"} ${data.dim ? "opacity-25" : ""}`}>
      <Handles />
      <p className="font-display text-[1.25rem] font-semibold uppercase leading-tight">{data.node.label}</p>
      <p className={`font-mono text-[0.875rem] ${data.on ? "text-white/85" : "text-ink-3"}`}>table {data.node.dataset}</p>
    </div>
  );
}

function MetricNode({ data }: NodeProps<Node<Data>>) {
  return (
    <div className={`w-[250px] border px-3 py-2 transition-opacity duration-300 ${data.on ? "border-blue bg-blue-tint ring-2 ring-blue" : "border-ink bg-paper"} ${data.dim ? "opacity-25" : ""}`}>
      <Handles />
      <p className="text-[1.05rem] font-semibold leading-tight text-ink">{data.node.label}</p>
      <p className="font-mono text-[0.95rem] text-blue-ink">{data.node.metric}</p>
    </div>
  );
}

function SubclassNode({ data }: NodeProps<Node<Data>>) {
  return (
    <div className={`w-[220px] border border-dashed px-3 py-2 transition-opacity duration-300 ${data.on ? "border-wrong bg-wrong-tint" : "border-ink-3 bg-paper"} ${data.dim ? "opacity-25" : ""}`}>
      <Handles />
      <p className="text-[1.05rem] font-semibold leading-tight text-ink">{data.node.label}</p>
      <p className="truncate font-mono text-[0.875rem] text-ink-3">{data.node.rule}</p>
    </div>
  );
}

const nodeTypes = { concept: ConceptNode, metric: MetricNode, subclass: SubclassNode };

/** Fit the graph once React Flow has measured its nodes, and again when the frame resizes.
    (React Flow 13 reads a numeric padding as pixels.) */
function AutoFit() {
  const flow = useReactFlow();
  const ready = useNodesInitialized();
  useEffect(() => {
    if (!ready) return;
    const fit = () => void flow.fitView({ padding: 32 });
    fit();
    const el = document.querySelector(".react-flow");
    const ro = el ? new ResizeObserver(fit) : null;
    if (el) ro!.observe(el);
    return () => ro?.disconnect();
  }, [ready, flow]);
  return null;
}

export default function OntologySheet() {
  const { data, error, loading, reload } = useApi<OntologyView>("/api/ontology");
  const [selected, setSelected] = useState<string>("m:net_revenue");
  const [tab, setTab] = useState<"details" | "glossary" | "sparql">("details");
  const [full, setFull] = useState(false);
  const { data: model } = useApi<ModelView>(full ? "/api/model" : null);
  const { nodes, edges } = useMemo(() => {
    if (!data) return { nodes: [] as Node<Data>[], edges: [] as Edge[] };
    const related = new Set<string>([selected]);
    for (const e of data.edges) {
      if (e.source === selected) related.add(e.target);
      if (e.target === selected) related.add(e.source);
    }
    const metrics = data.nodes.filter((n) => n.kind === "metric");
    const nodes: Node<Data>[] = data.nodes.map((n) => {
      const pos = n.kind === "concept" ? CONCEPT_POS[n.id] ?? { x: 380, y: 620 }
        : n.kind === "metric" ? { x: 0, y: metrics.indexOf(n) * 88 }
        : { x: 740, y: 10 + SUB_ORDER.indexOf(n.id) * 110 + (n.id === "s:TestCustomer" ? 0 : 120) };
      return { id: n.id, type: n.kind, position: pos, data: { node: n, on: n.id === selected, dim: !related.has(n.id) } };
    });
    const edges: Edge[] = data.edges.map((e) => {
      const touches = e.source === selected || e.target === selected;
      const base = { id: e.id, source: e.source, target: e.target };
      if (e.kind === "relationship") {
        const up = e.target === "c:customers";
        return { ...base, sourceHandle: up ? "t" : "b", targetHandle: up ? "b" : "t", label: e.label, type: "straight",
          style: { stroke: "var(--blue)", strokeWidth: 2 }, labelStyle: { fontSize: 15, fill: "var(--blue-ink)" },
          labelBgStyle: { fill: "var(--paper)" }, markerEnd: { type: MarkerType.ArrowClosed, color: "#0057ff" } };
      }
      if (e.kind === "subClassOf") {
        return { ...base, sourceHandle: "l", targetHandle: "r", style: { stroke: "var(--ink-3)", strokeDasharray: "5 4" },
          markerEnd: { type: MarkerType.Arrow, color: "#5a6270" } };
      }
      const excl = e.kind === "excludes";
      return { ...base, sourceHandle: "r", targetHandle: "l", hidden: excl && !touches,
        animated: touches && !excl,
        style: { stroke: excl ? "var(--wrong)" : touches ? "var(--blue)" : "var(--grid-strong)",
          strokeWidth: touches ? 2 : 1, strokeDasharray: excl ? "6 4" : undefined, opacity: touches || !selected ? 1 : 0.5 },
        label: touches && excl ? e.label : undefined, labelStyle: { fontSize: 15, fill: excl ? "var(--wrong)" : "var(--blue-ink)" },
        labelBgStyle: { fill: "var(--paper)" } };
    });
    return { nodes, edges };
  }, [data, selected]);

  const node = data?.nodes.find((n) => n.id === selected);

  return (
    <div>
      <SheetHeader
        n="03"
        title="The same file, as a knowledge graph"
        lede={<>The OSI file also becomes an ontology: business concepts, how they connect, the rules that define subsets like test customers, and what each metric leaves out.<span className="hidden sm:inline"> Click anything in the graph to see its details.</span></>}
      >
        {data && <p className="tabular font-display text-[1.5rem] font-semibold text-blue">{data.triples} <span className="text-[0.95rem] text-ink-3">RDF facts</span></p>}
      </SheetHeader>

      {loading && <div className="mt-8"><Loading label="Building the graph" /></div>}
      {error && <div className="mt-8"><ErrorNote message={error} onRetry={reload} /></div>}

      {data && (
        <div className="mt-8 grid gap-6 2xl:grid-cols-[minmax(0,2fr)_minmax(380px,1fr)]">
          <MetricList data={data} />
          <Panel className="hidden sm:flex" title="Metrics · Concepts · Rule-defined subsets" fill={false} bodyClassName="h-[640px]"
            action={
              <div className="flex items-center gap-4">
                <span className="hidden text-[0.75rem] text-ink-3 lg:inline">blue: joins · dashed: is a kind of · red: leaves out</span>
                <button type="button" onClick={() => setFull(true)}
                  className="inline-flex h-8 items-center gap-2 bg-blue px-3 text-[0.8125rem] font-semibold text-white transition-colors hover:bg-blue-ink">
                  <Maximize2 className="h-3.5 w-3.5" aria-hidden /> Full graph with columns
                </button>
              </div>
            }>
            <ReactFlow
              nodes={nodes} edges={edges} nodeTypes={nodeTypes} forceColorMode="light" fitView fitViewOptions={{ padding: 32 }}
              onNodeClick={(_, n) => { setSelected(n.id); setTab("details"); }}
              onPaneClick={() => setSelected("")}
              nodesDraggable={false} nodesConnectable={false} proOptions={{ hideAttribution: true }}
              minZoom={0.6} maxZoom={1.6}
            >
              <Background variant={BackgroundVariant.Dots} gap={16} size={1} color="#d3dcea" />
              <Controls showInteractive={false} position="bottom-right" />
              <AutoFit />
            </ReactFlow>
          </Panel>

          <Panel
            action={
              <div role="tablist" className="flex">
                {(["details", "glossary", "sparql"] as const).map((t) => (
                  <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                    className={`px-3 py-1.5 text-[0.8125rem] font-medium capitalize transition-colors ${tab === t ? "bg-blue text-white" : "text-ink-2 hover:text-blue"}`}>
                    {t === "sparql" ? "SPARQL" : t}
                  </button>
                ))}
              </div>
            }
            title={tab === "details" ? "Selected" : tab === "glossary" ? "Business glossary" : "Ask the graph"}
            bodyClassName="p-5"
          >
            {tab === "details" && <NodeDetails node={node} />}
            {tab === "glossary" && <Glossary onPick={(id) => { setSelected(id); setTab("details"); }} />}
            {tab === "sparql" && <Sparql samples={data.sample_queries} />}
          </Panel>
        </div>
      )}
      {full && data && model && <FullGraph onto={data} model={model} onClose={() => setFull(false)} />}
      {full && !model && <div className="fixed inset-0 z-[80] flex items-center justify-center bg-paper/90"><Loading label="Loading every column" /></div>}
      <NextSheet current="/ontology" />
    </div>
  );
}

function NodeDetails({ node }: { node?: GraphNode }) {
  if (!node) return <p className="text-ink-3">Click a metric, concept or subset in the graph.</p>;
  const kind = node.kind === "metric" ? "Metric" : node.kind === "concept" ? "Business concept (owl:Class)" : "Subset defined by a rule";
  return (
    <div className="space-y-5">
      <div>
        <h3 className="font-display text-[1.75rem] font-semibold uppercase leading-tight">{node.label}</h3>
        <p className="mt-1 text-[0.8125rem] text-ink-3">{kind}</p>
        {node.description && <p className="mt-2 text-ink-2">{node.description}</p>}
      </div>
      {node.rule && <div><p className="mb-1 text-[0.8125rem] text-ink-3">Rule</p><p className="font-mono text-[0.875rem]">{node.rule}</p></div>}
      {!!node.synonyms?.length && (
        <div><p className="mb-2 text-[0.8125rem] text-ink-3">Also called</p>
          <div className="flex flex-wrap gap-2">{node.synonyms.map((s) => <Chip key={s}>{s}</Chip>)}</div></div>
      )}
      {node.expression && <CodeView text={node.expression} language="sql" maxHeight="10rem" className="border border-grid" label="Formula" />}
      {!!node.fields?.length && (
        <div><p className="mb-2 text-[0.8125rem] text-ink-3">Fields</p>
          <p className="font-mono text-[0.8125rem] leading-relaxed text-ink-2">{node.fields.join(" · ")}</p></div>
      )}
    </div>
  );
}

function Glossary({ onPick }: { onPick: (id: string) => void }) {
  const [term, setTerm] = useState("GMV");
  const [hits, setHits] = useState<{ kind: string; name: string; label: string; matched_on: string[]; description: string }[] | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (t = term) => {
    setBusy(true);
    try { setHits((await getJSON<{ matches: typeof hits }>(`/api/glossary?term=${encodeURIComponent(t)}`)).matches); }
    finally { setBusy(false); }
  };
  return (
    <div className="space-y-4">
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); run(); }}>
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-3" aria-hidden />
          <input value={term} onChange={(e) => setTerm(e.target.value)} aria-label="Business word" className={`${inputClass} pl-9`} placeholder="revenue, GMV, geography…" />
        </div>
        <Button type="submit" loading={busy}>Look up</Button>
      </form>
      <div className="flex flex-wrap gap-2">
        {["sales", "AOV", "refund rate", "geography", "test account"].map((t) => (
          <Chip key={t} onClick={() => { setTerm(t); run(t); }}>{t}</Chip>
        ))}
      </div>
      {hits && hits.length === 0 && <p className="text-ink-3">No definition uses that word. Try another.</p>}
      {hits && hits.length > 0 && (
        <ul className="divide-y divide-grid border-y border-grid">
          {hits.map((h) => {
            const id = h.kind === "Metric" ? `m:${h.name}` : h.kind === "Dataset" ? `c:${h.name}` : null;
            return (
              <li key={h.name} className="py-3">
                <div className="flex items-baseline justify-between gap-3">
                  <span className="font-mono text-[0.875rem] text-ink">{h.name}</span>
                  <span className="text-[0.75rem] uppercase tracking-[0.08em] text-ink-3">{h.kind}</span>
                </div>
                <p className="text-[0.875rem] text-ink-2">matched “{h.matched_on.join("”, “")}”</p>
                {id && <button type="button" onClick={() => onPick(id)} className="mt-1 text-[0.8125rem] font-medium text-blue-ink underline">Show in graph</button>}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function Sparql({ samples }: { samples: { label: string; query: string }[] }) {
  const [i, setI] = useState(2);
  const [query, setQuery] = useState(samples[2]?.query ?? "");
  const [rows, setRows] = useState<Row[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true); setErr(null);
    try { setRows((await postJSON<{ rows: Row[] }>("/api/sparql", { query })).rows); }
    catch (e) { setErr((e as Error).message); setRows(null); }
    finally { setBusy(false); }
  };
  const cols = rows?.[0] ? Object.keys(rows[0]) : [];
  return (
    <div className="space-y-3">
      <select value={i} onChange={(e) => { const n = Number(e.target.value); setI(n); setQuery(samples[n].query); setRows(null); }}
        className={inputClass} aria-label="Example question">
        {samples.map((s, n) => <option key={s.label} value={n}>{s.label}</option>)}
      </select>
      <textarea value={query} onChange={(e) => setQuery(e.target.value)} rows={7} spellCheck={false} aria-label="SPARQL query"
        className="w-full border border-ink-3 bg-paper p-3 font-mono text-[0.75rem] leading-relaxed focus:border-blue focus:outline-none" />
      <Button onClick={run} loading={busy}>Run query</Button>
      {err && <p className="text-wrong">{err}</p>}
      {rows && (
        <div className="max-h-64 overflow-auto border border-grid">
          <table className="w-full text-left text-[0.8125rem]">
            <thead className="sticky top-0 bg-surface"><tr>{cols.map((c) => <th key={c} className="px-3 py-2 font-semibold text-ink-2">{c}</th>)}</tr></thead>
            <tbody>{rows.map((r, n) => <tr key={n} className="border-t border-grid">{cols.map((c) => <td key={c} className="px-3 py-1.5 font-mono text-ink">{String(r[c] ?? "")}</td>)}</tr>)}</tbody>
          </table>
          {rows.length === 0 && <p className="p-3 text-ink-3">No results.</p>}
        </div>
      )}
    </div>
  );
}

/** Phones get the same facts as a list: what each metric reads from and what it leaves out. */
function MetricList({ data }: { data: OntologyView }) {
  const label = (id: string) => data.nodes.find((n) => n.id === id)?.label ?? id;
  return (
    <Panel className="sm:hidden" title="Each metric, as the graph sees it">
      <p className="px-4 pt-3 text-[0.8125rem] text-ink-3">The interactive graph needs a wider screen.</p>
      <ul className="divide-y divide-grid">
        {data.nodes.filter((n) => n.kind === "metric").map((m) => {
          const reads = data.edges.filter((e) => e.source === m.id && e.kind === "dependsOn").map((e) => label(e.target));
          const excl = data.edges.filter((e) => e.source === m.id && e.kind === "excludes").map((e) => label(e.target));
          return (
            <li key={m.id} className="px-4 py-3">
              <p className="font-semibold text-ink">{m.label}</p>
              <p className="text-[0.875rem] text-ink-2"><span className="text-blue-ink">Reads</span> {reads.join(", ")}</p>
              {excl.length > 0 && <p className="text-[0.875rem] text-ink-2"><span className="text-wrong">Leaves out</span> {excl.join(", ")}</p>}
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

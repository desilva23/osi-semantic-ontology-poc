"use client";

import { useState } from "react";
import { CodeView } from "@/components/code";
import { NextSheet } from "@/components/shell";
import { Chip, Diagonal, ErrorNote, Loading, Mark, Panel, SheetHeader } from "@/components/ui";
import { useApi } from "@/lib/api";
import type { ModelView } from "@/lib/types";

type Sel = { kind: "metric" | "dataset" | "relationship"; name: string };

export default function ModelSheet() {
  const { data, error, loading, reload } = useApi<ModelView>("/api/model");
  const [sel, setSel] = useState<Sel>({ kind: "metric", name: "net_revenue" });

  const span = data?.spans?.[`${sel.kind}:${sel.name}`];
  const warnings = data?.validation.issues.filter((i) => i.level !== "error").length ?? 0;

  return (
    <div>
      <SheetHeader
        n="02"
        title="One file holds the meaning"
        lede={<>An OSI file is a plain, vendor-neutral YAML file. It says what each table is, how tables connect, and exactly how every business number is calculated, plus the words people use for it.</>}
      >
        {data && (
          <div className="flex flex-col items-start gap-1 border border-blue bg-paper px-4 py-3">
            <Mark ok={data.validation.errors === 0} label={data.validation.errors === 0 ? "Valid OSI model" : `${data.validation.errors} errors`} />
            <span className="text-[0.8125rem] text-ink-3">
              Spec {data.version}{warnings ? ` · ${warnings} note${warnings > 1 ? "s" : ""}` : ""} · every metric compiles
            </span>
          </div>
        )}
      </SheetHeader>

      {loading && <div className="mt-8"><Loading label="Reading the OSI file" /></div>}
      {error && <div className="mt-8"><ErrorNote message={error} onRetry={reload} /></div>}

      {data && (
        <div className="mt-8 grid gap-6 xl:grid-cols-[280px_minmax(0,1fr)_minmax(0,1.1fr)]">
          <Panel title="Definitions" bodyClassName="py-1">
            <Group label="Metrics" items={data.metrics.map((m) => ({ name: m.name, sub: m.label }))} kind="metric" sel={sel} onSelect={setSel} />
            <Group label="Tables" items={data.datasets.map((d) => ({ name: d.name, sub: `${d.fields.length} fields` }))} kind="dataset" sel={sel} onSelect={setSel} />
            <Group label="Relationships" items={data.relationships.map((r) => ({ name: r.name, sub: `${r.from} → ${r.to}` }))} kind="relationship" sel={sel} onSelect={setSel} />
          </Panel>

          <Panel title="Definition" className="xl:sticky xl:top-24 xl:self-start" bodyClassName="p-5 sm:p-6">
            <Detail data={data} sel={sel} />
          </Panel>

          {/* Pinned beside the long definitions list instead of stretching to its height. */}
          <Panel title="retail.osi.yaml" className="xl:sticky xl:top-24 xl:self-start" bodyClassName="">
            <CodeView text={data.yaml} highlights={span ? [{ start: span[0], end: span[1] }] : []}
              maxHeight="calc(100vh - 10rem)" label="OSI model YAML" />
          </Panel>
        </div>
      )}
      <NextSheet current="/model" />
    </div>
  );
}

function Group({ label, items, kind, sel, onSelect }: {
  label: string; items: { name: string; sub: string }[]; kind: Sel["kind"]; sel: Sel; onSelect: (s: Sel) => void;
}) {
  return (
    <div className="pb-2">
      <h3 className="px-4 pb-1 pt-3 text-[0.75rem] font-semibold uppercase tracking-[0.1em] text-ink-3">{label}</h3>
      <ul>
        {items.map((it) => {
          const on = sel.kind === kind && sel.name === it.name;
          return (
            <li key={it.name}>
              <button type="button" onClick={() => onSelect({ kind, name: it.name })} aria-pressed={on}
                className={`flex w-full items-center gap-2 px-4 py-2 text-left transition-colors ${on ? "bg-blue text-white" : "hover:bg-blue-tint"}`}>
                <span className="min-w-0 flex-1">
                  <span className={`block truncate font-mono text-[0.8125rem] ${on ? "text-white" : "text-ink"}`}>{it.name}</span>
                  <span className={`block truncate text-[0.8125rem] ${on ? "text-white/85" : "text-ink-3"}`}>{it.sub}</span>
                </span>
                {on && <Diagonal className="h-4 w-4 shrink-0 text-white" />}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Detail({ data, sel }: { data: ModelView; sel: Sel }) {
  if (sel.kind === "metric") {
    const m = data.metrics.find((x) => x.name === sel.name)!;
    return (
      <div className="space-y-6">
        <div>
          <h3 className="font-display text-[1.75rem] font-semibold uppercase leading-tight">{m.label}</h3>
          <p className="font-mono text-[0.8125rem] text-blue-ink">{m.name}</p>
          <p className="mt-3 max-w-[60ch] text-[1rem] text-ink-2">{m.description}</p>
        </div>
        <Block title="How it is calculated">
          <CodeView text={m.expression.replace(/ (THEN|ELSE|AND|\/ NULLIF|END\))/g, "\n  $1")} language="sql" maxHeight="14rem" className="border border-grid" label={`${m.name} formula`} />
        </Block>
        <Block title="Words people use for it">
          <div className="flex flex-wrap gap-2">{m.synonyms.map((s) => <Chip key={s}>{s}</Chip>)}</div>
        </Block>
        <div className="grid gap-6 sm:grid-cols-2">
          <Block title="Leaves out">
            <ul className="space-y-1.5">
              {m.excludes.map((x) => (
                <li key={x} className="flex items-center gap-2 text-ink"><span className="h-2 w-2 bg-wrong" aria-hidden />{x}</li>
              ))}
            </ul>
          </Block>
          <Block title="Reads from">
            <ul className="space-y-1.5">
              {m.datasets.map((d) => (
                <li key={d} className="flex items-center gap-2 font-mono text-[0.875rem] text-ink"><span className="h-2 w-2 bg-blue" aria-hidden />{d}</li>
              ))}
            </ul>
          </Block>
        </div>
      </div>
    );
  }
  if (sel.kind === "dataset") {
    const d = data.datasets.find((x) => x.name === sel.name)!;
    return (
      <div className="space-y-5">
        <div>
          <h3 className="font-display text-[1.75rem] font-semibold uppercase leading-tight">{d.name}</h3>
          <p className="font-mono text-[0.8125rem] text-blue-ink">{d.source}</p>
          <p className="mt-3 max-w-[60ch] text-ink-2">{d.description}</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-[0.875rem]">
            <thead>
              <tr className="border-b border-blue text-[0.75rem] uppercase tracking-[0.08em] text-ink-3">
                <th className="py-2 pr-3 font-semibold">Field</th><th className="py-2 pr-3 font-semibold">Type</th><th className="py-2 font-semibold">Meaning</th>
              </tr>
            </thead>
            <tbody>
              {d.fields.map((f) => (
                <tr key={f.name} className="border-b border-grid align-top">
                  <td className="py-2 pr-3 font-mono text-ink">{f.name}{f.hidden && <span className="ml-2 text-[0.75rem] text-ink-3">hidden</span>}</td>
                  <td className="py-2 pr-3 text-ink-2">{f.datatype}{f.is_time ? " · time" : ""}</td>
                  <td className="py-2 text-ink-2">{f.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }
  const r = data.relationships.find((x) => x.name === sel.name)!;
  return (
    <div className="space-y-6">
      <div>
        <h3 className="font-display text-[1.75rem] font-semibold uppercase leading-tight">{r.from} → {r.to}</h3>
        <p className="font-mono text-[0.8125rem] text-blue-ink">{r.name}</p>
      </div>
      <div className="flex items-center gap-4 border border-grid bg-surface p-5">
        <span className="border border-blue bg-paper px-3 py-2 font-mono">{r.from}</span>
        <span className="flex flex-1 items-center gap-2 text-[0.8125rem] text-ink-3"><span className="h-px flex-1 bg-blue" />many to one<span className="h-px flex-1 bg-blue" /></span>
        <span className="border border-blue bg-paper px-3 py-2 font-mono">{r.to}</span>
      </div>
      <Block title="Joined on"><p className="font-mono text-[0.875rem] text-ink">{r.on.join(" AND ")}</p></Block>
      <p className="max-w-[60ch] text-ink-2">Each {r.from.replace(/s$/, "")} row has exactly one {r.to.replace(/s$/, "")}. The compiler only follows many-to-one joins from the fact table, so totals never double count.</p>
    </div>
  );
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <h4 className="mb-2 text-[0.75rem] font-semibold uppercase tracking-[0.1em] text-ink-3">{title}</h4>
      {children}
    </div>
  );
}

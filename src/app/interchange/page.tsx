"use client";

import { useEffect, useState } from "react";
import { CodeView } from "@/components/code";
import { NextSheet } from "@/components/shell";
import { ErrorNote, Loading, Mark, Panel, SheetHeader, inputClass } from "@/components/ui";
import { formatMetric, postJSON, useApi } from "@/lib/api";
import type { InterchangeView, Row } from "@/lib/types";

const DIMENSIONS = ["", "customers.region", "products.category", "orders.channel", "customers.segment"];

export default function InterchangeSheet() {
  const { data, error, loading, reload } = useApi<InterchangeView>("/api/interchange");
  const [dimension, setDimension] = useState("");
  const [cmp, setCmp] = useState<{ dimension: string; rows: Row[]; allMatch: boolean | null } | null>(null);
  const [tab, setTab] = useState<"export" | "roundtrip">("roundtrip");

  useEffect(() => {
    let live = true;
    postJSON<{ rows: Row[]; all_match: boolean }>("/api/interchange/compare", { dimension: dimension || null })
      .then((r) => live && setCmp({ dimension, rows: r.rows, allMatch: r.all_match }))
      .catch(() => live && setCmp({ dimension, rows: [], allMatch: null }));
    return () => { live = false; };
  }, [dimension]);
  const rows = cmp?.dimension === dimension ? cmp.rows : null;
  const allMatch = cmp?.allMatch ?? null;

  const matching = rows?.filter((r) => r.match).length ?? 0;
  const dimCol = rows?.[0] ? Object.keys(rows[0]).find((k) => !["metric", "hand_written_osi", "converted_from_snowflake", "difference", "match"].includes(k)) : undefined;

  return (
    <div>
      <SheetHeader
        n="07"
        title="A Snowflake model, carried by OSI"
        lede={<>Suppose the definitions already live in Snowflake as a semantic view. Convert it to OSI, run both, and compare every number; then convert it back and look for anything lost.</>}
      />

      {loading && <div className="mt-8"><Loading label="Converting" /></div>}
      {error && <div className="mt-8"><ErrorNote message={error} onRetry={reload} /></div>}

      {data && (
        <>
          <div className="mt-8 grid border-l border-t border-blue sm:grid-cols-2 xl:grid-cols-4">
            <Stat figure={`${data.tables} → ${data.datasets}`} label="Snowflake tables became OSI datasets" />
            <Stat figure={data.converted_valid ? "Valid" : "Invalid"} label="converted OSI passes validation" ok={data.converted_valid} />
            <Stat figure={rows ? `${matching}/${rows.length}` : "…"} label="results identical to the hand-written OSI model" ok={allMatch ?? undefined} />
            <Stat figure={String(data.round_trip_diff.length)} label="differences after Snowflake → OSI → Snowflake" ok={data.round_trip_diff.length === 0} />
          </div>

          <div className="mt-6 grid gap-6 xl:grid-cols-2">
            <Panel title="Snowflake semantic view (YAML)"><CodeView text={data.snowflake_yaml} maxHeight="26rem" label="Snowflake YAML" /></Panel>
            <Panel title="Converted to OSI"><CodeView text={data.osi_yaml} maxHeight="26rem" label="OSI YAML" /></Panel>
          </div>
          <ul className="mt-3 grid gap-x-8 gap-y-1 text-[0.875rem] text-ink-2 md:grid-cols-2">
            {data.import_notes.map((n) => <li key={n} className="flex gap-2"><span className="mt-2 h-1.5 w-1.5 shrink-0 bg-blue" aria-hidden />{n}</li>)}
          </ul>

          <Panel className="mt-8" title="Do both models give the same numbers? · Q3 2026"
            action={
              <div className="w-56">
                <select value={dimension} onChange={(e) => setDimension(e.target.value)} className={`${inputClass} h-9`} aria-label="Break down by">
                  {DIMENSIONS.map((d) => <option key={d} value={d}>{d ? `by ${d}` : "Totals"}</option>)}
                </select>
              </div>
            }>
            {!rows ? <Loading label="Running both models" /> : (
              <div className="max-h-[28rem] overflow-auto">
                <p className="px-4 pt-2 text-[0.75rem] text-ink-3 sm:hidden">Swipe the table sideways to see every column.</p>
                <table className="w-full min-w-[620px] text-left text-[0.875rem]">
                  <thead className="sticky top-0 bg-paper">
                    <tr className="border-b border-blue text-[0.75rem] uppercase tracking-[0.08em] text-ink-3">
                      <th className="px-4 py-2 font-semibold">Metric</th>
                      {dimCol && <th className="px-4 py-2 font-semibold">{dimCol}</th>}
                      <th className="px-4 py-2 text-right font-semibold">Hand-written OSI</th>
                      <th className="px-4 py-2 text-right font-semibold">From Snowflake</th>
                      <th className="px-4 py-2 font-semibold">Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i} className="border-b border-grid">
                        <td className="px-4 py-2 font-mono text-[0.8125rem] text-ink">{String(r.metric)}</td>
                        {dimCol && <td className="px-4 py-2 text-ink-2">{String(r[dimCol])}</td>}
                        <td className="tabular px-4 py-2 text-right">{formatMetric(String(r.metric), Number(r.hand_written_osi))}</td>
                        <td className="tabular px-4 py-2 text-right">{formatMetric(String(r.metric), Number(r.converted_from_snowflake))}</td>
                        <td className="px-4 py-2"><Mark ok={Boolean(r.match)} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <Panel className="mt-8"
            action={
              <div role="tablist" className="flex">
                {([["roundtrip", "Round trip"], ["export", "Export OSI → Snowflake"]] as const).map(([k, l]) => (
                  <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                    className={`px-3 py-1.5 text-[0.8125rem] font-medium ${tab === k ? "bg-blue text-white" : "text-ink-2 hover:text-blue"}`}>{l}</button>
                ))}
              </div>
            }
            title={tab === "roundtrip" ? "Snowflake → OSI → Snowflake" : "Hand-written OSI → Snowflake"}
          >
            {tab === "roundtrip" ? (
              <div className="grid gap-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
                <div className="space-y-3 border-b border-grid p-5 lg:border-b-0 lg:border-r">
                  <Mark ok={data.round_trip_diff.length === 0} label={data.round_trip_diff.length === 0 ? "Lossless" : `${data.round_trip_diff.length} differences`} />
                  <p className="text-ink-2">The view comes back identical. Details only Snowflake understands (sample values, verified queries, the original derived-metric formulas) travel inside OSI’s <span className="font-mono text-[0.875rem]">nonportable_extensions</span>, which other OSI tools ignore.</p>
                </div>
                <CodeView text={data.round_trip_yaml} maxHeight="22rem" label="Round-tripped YAML" />
              </div>
            ) : (
              <div className="grid gap-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
                <div className="space-y-2 border-b border-grid p-5 lg:border-b-0 lg:border-r">
                  <p className="text-ink-2">What Snowflake can’t hold is reported, not dropped silently:</p>
                  <ul className="space-y-1.5 text-[0.875rem] text-ink">
                    {data.export_notes.map((n) => <li key={n} className="flex gap-2"><span className="mt-2 h-1.5 w-1.5 shrink-0 bg-blue" aria-hidden />{n}</li>)}
                  </ul>
                  <p className="pt-2 text-[0.8125rem] text-ink-3">Not yet loaded into a live Snowflake account.</p>
                </div>
                <CodeView text={data.export_yaml} maxHeight="22rem" label="Exported Snowflake YAML" />
              </div>
            )}
          </Panel>
        </>
      )}
      <NextSheet current="/interchange" />
    </div>
  );
}

function Stat({ figure, label, ok }: { figure: string; label: string; ok?: boolean }) {
  return (
    <div className="border-b border-r border-blue bg-paper p-5">
      <p className={`tabular font-display text-[2.5rem] font-semibold leading-none ${ok === undefined ? "text-ink" : ok ? "text-match" : "text-wrong"}`}>{figure}</p>
      <p className="mt-2 text-ink-2">{label}</p>
    </div>
  );
}

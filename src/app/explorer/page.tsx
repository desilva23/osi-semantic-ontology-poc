"use client";

import { useEffect, useMemo, useState } from "react";
import { BarChart, LineChart, periodLabel } from "@/components/charts";
import { CodeView } from "@/components/code";
import { useModes } from "@/components/modes";
import { NextSheet } from "@/components/shell";
import { Chip, ErrorNote, Field, Loading, Panel, SheetHeader, inputClass } from "@/components/ui";
import { formatMetric, postJSON, useApi } from "@/lib/api";
import type { Catalog, QueryResult } from "@/lib/types";

export default function ExplorerSheet() {
  const { data: catalog, error: catErr } = useApi<Catalog>("/api/catalog");
  const { construction } = useModes();
  const [metric, setMetric] = useState("net_revenue");
  const [dimension, setDimension] = useState("customers.region");
  const [grain, setGrain] = useState("quarter");
  const [start, setStart] = useState("2026-01-01");
  const [end, setEnd] = useState("2026-12-31");
  const [result, setResult] = useState<{ key: string; res: QueryResult | null; err: string | null } | null>(null);

  const dim = catalog?.dimensions.find((d) => d.name === dimension);
  const isTime = Boolean(dim?.is_time);

  const reqKey = [metric, dimension, grain, start, end, isTime].join("|");
  useEffect(() => {
    let live = true;
    postJSON<QueryResult>("/api/query", {
      metrics: [metric], dimensions: dimension ? [dimension] : [], time_grain: isTime ? grain : null,
      start_date: start || null, end_date: end || null,
      order_by: !isTime && dimension ? metric : null,
    })
      .then((r) => live && setResult({ key: reqKey, res: r, err: null }))
      .catch((e: Error) => live && setResult((prev) => ({ key: reqKey, res: prev?.res ?? null, err: e.message })));
    return () => { live = false; };
  }, [reqKey, metric, dimension, grain, start, end, isTime]);
  const busy = result?.key !== reqKey;
  const res = result?.res && result.key === reqKey ? result.res : null;
  const err = result?.key === reqKey ? result.err : null;

  const series = useMemo(() => {
    if (!res || !dimension) return [];
    const key = res.columns[0];
    return res.rows.map((r) => ({
      label: isTime ? periodLabel(String(r[key]), grain) : String(r[key]),
      value: Number(r[metric] ?? 0),
    }));
  }, [res, dimension, isTime, grain, metric]);

  const label = catalog?.metrics.find((m) => m.name === metric)?.label ?? metric;
  const total = res && !dimension ? Number(res.rows[0]?.[metric] ?? 0) : null;

  return (
    <div>
      <SheetHeader
        n="04"
        title="Ask with clicks, get correct SQL"
        lede={<>No AI on this sheet. Pick a governed metric and how to break it down; the compiler reads the OSI file and writes the SQL, joins and filters included. Turn on Show construction to read it.</>}
      />

      {catErr && <div className="mt-8"><ErrorNote message={catErr} /></div>}
      {!catalog && !catErr && <div className="mt-8"><Loading label="Loading the catalogue" /></div>}

      {catalog && (
        <>
          <div className="mt-8 border border-blue bg-paper p-5">
            <h2 className="sr-only">Query controls</h2>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Metric">
              {catalog.metrics.map((m) => (
                <Chip key={m.name} active={m.name === metric} onClick={() => setMetric(m.name)} title={m.description}>{m.label}</Chip>
              ))}
            </div>
            <div className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <Field label="Break down by">
                <select value={dimension} onChange={(e) => setDimension(e.target.value)} className={inputClass}>
                  <option value="">No breakdown (total)</option>
                  {catalog.dimensions.filter((d) => !["Integer", "Decimal"].includes(d.datatype ?? "")).map((d) => (
                    <option key={d.name} value={d.name}>{d.name}</option>
                  ))}
                </select>
              </Field>
              <Field label="Time grain">
                <select value={grain} onChange={(e) => setGrain(e.target.value)} disabled={!isTime} className={`${inputClass} disabled:opacity-50`}>
                  {catalog.grains.map((g) => <option key={g} value={g}>{g}</option>)}
                </select>
              </Field>
              <Field label="From">
                <input type="date" value={start} onChange={(e) => setStart(e.target.value)} className={inputClass} />
              </Field>
              <Field label="To">
                <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className={inputClass} />
              </Field>
            </div>
          </div>

          {err && <div className="mt-6"><ErrorNote message={err} /></div>}

          <div className={`mt-6 grid gap-6 ${construction ? "xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" : ""}`}>
            <Panel title={`${label}${dimension ? ` by ${dimension.split(".")[1].replace(/_/g, " ")}` : ""}`}
              action={busy ? <span className="text-[0.8125rem] text-ink-3">Updating…</span> : null} bodyClassName="p-5">
              {!res ? <Loading label="Running" /> : total !== null ? (
                <p className="tabular py-10 text-center font-display text-[clamp(2.5rem,6vw,5rem)] font-semibold text-blue">
                  {formatMetric(metric, total)}
                </p>
              ) : series.length === 0 ? (
                <p className="dots py-16 text-center text-ink-3">No rows for this range. Widen the dates.</p>
              ) : isTime ? (
                <LineChart data={series} format={(v) => formatMetric(metric, v)} label={label} />
              ) : (
                <BarChart data={series} format={(v) => formatMetric(metric, v)} label={label} />
              )}
              {res && dimension && series.length > 0 && (
                <table className="mt-4 w-full text-left text-[0.875rem]">
                  <thead><tr className="border-b border-blue text-[0.75rem] uppercase tracking-[0.08em] text-ink-3">
                    <th className="py-2 font-semibold">{res.columns[0].replace(/_/g, " ")}</th>
                    <th className="py-2 text-right font-semibold">{label}</th></tr></thead>
                  <tbody>
                    {res.rows.map((r, i) => (
                      <tr key={i} className="border-b border-grid">
                        <td className="py-1.5 text-ink-2">{isTime ? periodLabel(String(r[res.columns[0]]), grain) : String(r[res.columns[0]])}</td>
                        <td className="tabular py-1.5 text-right font-medium text-ink">{formatMetric(metric, Number(r[metric]))}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Panel>

            {construction && res && (
              <Panel title="Construction · SQL written by the compiler" bodyClassName="">
                <CodeView text={res.sql} language="sql" maxHeight="34rem" label="Generated SQL" />
                <p className="border-t border-grid px-4 py-2 font-mono text-[0.75rem] text-ink-3">parameters: [{res.params.join(", ")}]</p>
              </Panel>
            )}
          </div>
        </>
      )}
      <NextSheet current="/explorer" />
    </div>
  );
}

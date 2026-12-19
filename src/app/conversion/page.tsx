"use client";

import { ArrowRight } from "lucide-react";
import { useMemo, useState } from "react";
import { CodeView } from "@/components/code";
import { NextSheet } from "@/components/shell";
import { Diagonal, ErrorNote, Loading, Mark, SheetHeader, inputClass } from "@/components/ui";
import { formatMetric, useApi } from "@/lib/api";
import type { Concept, ConversionView, PaneFile } from "@/lib/types";

type PaneKey = "snowflake" | "osi" | "dbt";
const PANES: { key: PaneKey; step: string; name: string }[] = [
  { key: "snowflake", step: "1", name: "Snowflake semantic view" },
  { key: "osi", step: "2", name: "OSI · open standard" },
  { key: "dbt", step: "3", name: "dbt MetricFlow" },
];

export default function ConversionSheet() {
  const { data, error, loading, reload } = useApi<ConversionView>("/api/conversion");
  const [conceptId, setConceptId] = useState("net_revenue");
  const concept = data?.concepts.find((c) => c.id === conceptId);

  return (
    <div>
      <SheetHeader
        n="08"
        title="One tool’s model to another"
        lede={<>The Snowflake semantic view is converted to OSI, and OSI is converted to a dbt project. Pick a definition to see it in all three formats at once, and what had to change on the way.</>}
      />

      {loading && <div className="mt-8"><Loading label="Converting Snowflake → OSI → dbt" /></div>}
      {error && <div className="mt-8"><ErrorNote message={error} onRetry={reload} /></div>}

      {data && concept && (
        <>
          <div className="mt-8 border border-blue bg-paper">
            <div className="flex flex-wrap border-b border-blue" role="tablist" aria-label="Definitions">
              {data.concepts.map((c) => {
                const on = c.id === conceptId;
                return (
                  <button key={c.id} role="tab" aria-selected={on} onClick={() => setConceptId(c.id)}
                    className={`-mb-px flex items-baseline gap-2 border-b border-r border-grid px-4 py-3 text-left transition-colors ${on ? "bg-blue text-white" : "bg-paper text-ink hover:bg-blue-tint"}`}>
                    <span className={`tabular font-display text-[0.875rem] font-semibold ${on ? "text-white" : "text-blue"}`}>{c.ref}</span>
                    <span className="font-mono text-[0.8125rem]">{c.label}</span>
                  </button>
                );
              })}
            </div>
            <div className="flex flex-col gap-1 bg-blue-tint px-5 py-4 sm:flex-row sm:items-start sm:gap-5">
              <p className="shrink-0 text-[0.75rem] font-semibold uppercase tracking-[0.1em] text-blue-ink sm:pt-1">{concept.kind} · what changed</p>
              <p className="max-w-[90ch] text-[1.0625rem] leading-snug text-ink">{concept.change}</p>
            </div>
          </div>

          <div className="mt-6 grid gap-6 2xl:grid-cols-3 xl:grid-cols-3">
            {PANES.map((p, i) => (
              <FormatPane key={p.key} pane={p} files={data.panes[p.key].files} concept={concept} arrow={i < 2} />
            ))}
          </div>

          <Proof data={data} />
        </>
      )}
      <NextSheet current="/conversion" />
    </div>
  );
}

function FormatPane({ pane, files, concept, arrow }: {
  pane: (typeof PANES)[number]; files: PaneFile[]; concept: Concept; arrow: boolean;
}) {
  const hits = concept.highlights[pane.key];
  const firstFile = hits[0]?.file ?? files[0].path;
  const [picked, setPicked] = useState<{ concept: string; path: string } | null>(null);
  const path = picked?.concept === concept.id ? picked.path : firstFile;
  const setPath = (p: string) => setPicked({ concept: concept.id, path: p });
  const file = files.find((f) => f.path === path) ?? files[0];
  const ranges = hits.filter((h) => h.file === file.path).map((h) => ({ start: h.start, end: h.end }));
  const filesWithHits = useMemo(() => new Set(hits.map((h) => h.file)), [hits]);

  return (
    <section className="relative flex min-w-0 flex-col border border-blue bg-paper">
      <header className="flex items-center gap-3 border-b border-blue px-4 py-3">
        <span className="tabular flex h-8 w-8 items-center justify-center bg-blue font-display text-[1rem] font-semibold text-white">{pane.step}</span>
        <h2 className="font-display text-[1.05rem] font-semibold uppercase tracking-[0.01em]">{pane.name}</h2>
        {arrow && <ArrowRight className="ml-auto hidden h-5 w-5 text-blue xl:block" aria-hidden />}
      </header>
      {files.length > 1 ? (
        <div className="border-b border-grid px-3 py-2">
          <select value={file.path} onChange={(e) => setPath(e.target.value)} aria-label="dbt file" className={`${inputClass} h-9 text-[0.8125rem]`}>
            {files.map((f) => <option key={f.path} value={f.path}>{f.path.replace(/^models\//, "")}</option>)}
          </select>
        </div>
      ) : (
        <p className="border-b border-grid px-4 py-2 font-mono text-[0.8125rem] text-ink-3">{file.path}</p>
      )}
      <CodeView text={file.text} language={file.language} highlights={ranges} focus maxHeight="30rem" label={pane.name} />
      {hits.length > 1 && (
        <p className="border-t border-grid px-4 py-2 text-[0.8125rem] text-ink-3">
          Appears in {hits.length} places{filesWithHits.size > 1 ? ` across ${filesWithHits.size} files: ${[...filesWithHits].map((f) => f.split("/").pop()).join(", ")}` : ""}.
        </p>
      )}
    </section>
  );
}

function Proof({ data }: { data: ConversionView }) {
  const ev = data.evidence;
  const [check, setCheck] = useState(ev.checks[1]?.check ?? ev.checks[0].check);
  const chk = ev.checks.find((c) => c.check === check)!;
  const values = ev.checks.flatMap((c) => c.comparisons);
  const matching = values.filter((v) => v.match).length;
  const cmd = `mf query --metrics ${[...new Set(chk.comparisons.map((c) => c.metric))].join(",")}` +
    (chk.group_by.length ? ` --group-by ${chk.group_by.join(",")}` : "") +
    (chk.start ? ` --start-time ${chk.start} --end-time ${chk.end}` : "");

  return (
    <section aria-labelledby="proof" className="mt-10">
      <div className="grid border border-blue bg-paper lg:grid-cols-[minmax(0,0.9fr)_minmax(0,2fr)]">
        <div className="flex flex-col justify-between gap-6 border-b border-blue p-6 lg:border-b-0 lg:border-r">
          <div>
            <h2 id="proof" className="font-display text-[1.5rem] font-semibold uppercase">Checked with the real dbt</h2>
            <p className="mt-2 text-ink-2">The generated project was built and queried with dbt {ev.versions.dbt} and MetricFlow {ev.versions.metricflow}, then every value compared with OSI.</p>
          </div>
          <p className="tabular font-display text-[clamp(3rem,6vw,5rem)] font-semibold leading-none text-match">
            {matching}<span className="text-ink-3">/{values.length}</span>
          </p>
          <ul className="space-y-1.5 text-[0.875rem]">
            <li><Mark ok={ev.dbt_build === "PASS"} label="dbt build: 6 models" /></li>
            <li><Mark ok={ev.mf_validate_configs.startsWith("PASS")} label="mf validate-configs: 0 errors, 0 warnings" /></li>
            <li><Mark ok={ev.all_match} label={`${matching} of ${values.length} values equal OSI`} /></li>
          </ul>
          <p className="text-[0.8125rem] text-ink-3">Recorded run of {ev.generated_at.slice(0, 10)}, on DuckDB. dbt isn’t installed on this host, so the saved results are shown; a test fails if they go stale.</p>
        </div>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3 border-b border-grid px-4 py-3">
            <select value={check} onChange={(e) => setCheck(e.target.value)} aria-label="Breakdown" className={`${inputClass} h-9 w-auto`}>
              {ev.checks.map((c) => <option key={c.check} value={c.check}>{c.check}</option>)}
            </select>
            <code className="min-w-0 flex-1 truncate font-mono text-[0.75rem] text-ink-3" title={cmd}><Diagonal className="mr-1 inline h-3 w-3 text-blue" />{cmd}</code>
          </div>
          <p className="px-4 pt-2 text-[0.75rem] text-ink-3 sm:hidden">Swipe the table sideways to see every column.</p>
          <div className="max-h-[26rem] overflow-auto">
            <table className="w-full min-w-[620px] text-left text-[0.875rem]">
              <thead className="sticky top-0 bg-paper">
                <tr className="border-b border-blue text-[0.75rem] uppercase tracking-[0.08em] text-ink-3">
                  <th className="px-4 py-2 font-semibold">Breakdown</th><th className="px-4 py-2 font-semibold">Metric</th>
                  <th className="px-4 py-2 text-right font-semibold">OSI</th><th className="px-4 py-2 text-right font-semibold">dbt MetricFlow</th>
                  <th className="px-4 py-2 font-semibold">Result</th>
                </tr>
              </thead>
              <tbody>
                {chk.comparisons.map((c, i) => (
                  <tr key={i} className="border-b border-grid">
                    <td className="px-4 py-1.5 text-ink-2">{c.breakdown}</td>
                    <td className="px-4 py-1.5 font-mono text-[0.8125rem]">{c.metric}</td>
                    <td className="tabular px-4 py-1.5 text-right">{formatMetric(c.metric, c.osi)}</td>
                    <td className="tabular px-4 py-1.5 text-right">{formatMetric(c.metric, c.metricflow)}</td>
                    <td className="px-4 py-1.5"><Mark ok={c.match} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </section>
  );
}

"use client";

import Link from "next/link";
import { Ban, Coins, Percent, Undo2 } from "lucide-react";
import { BarChart, quarterLabel } from "@/components/charts";
import { NextSheet } from "@/components/shell";
import { Diagonal, ErrorNote, LinkButton, Loading, Panel, SheetHeader } from "@/components/ui";
import { fmt, useApi } from "@/lib/api";
import type { Overview } from "@/lib/types";

const TRAP_ICON = { currency: Coins, status: Undo2, discount: Percent, test_accounts: Ban } as const;
const TRAP_FIX: Record<string, string> = {
  currency: "net_revenue multiplies by fx_rates.usd_rate",
  status: "only status = 'completed' is recognised",
  discount: "gross_amount − discount_amount",
  test_accounts: "NOT customers.is_test",
};

export function ProblemSheet() {
  const { data, error, loading, reload } = useApi<Overview>("/api/overview");

  return (
    <div>
      <SheetHeader
        n="01"
        title="Same question, two answers"
        lede={<>What was revenue in Q3 2026? Summing the raw sales column gives one number. The governed definition in the OSI file gives another. Only one of them is right.</>}
      >
        <LinkButton href="/model" className="shrink-0">Next: the OSI model</LinkButton>
      </SheetHeader>

      {loading && <div className="mt-8"><Loading label="Computing both answers" /></div>}
      {error && <div className="mt-8"><ErrorNote message={error} onRetry={reload} /></div>}

      {data && (
        <>
          {/* The thesis: two figures set as a specimen, one row each, joined by the overstatement. */}
          <section aria-label="Raw versus governed revenue" className="mt-8 border border-blue bg-paper">
            <FigureRow
              tone="raw"
              title="Raw table, summed"
              detail="SUM(gross_amount) for Q3 2026, straight from the orders table. Mixed currencies, so not even a dollar figure."
              figure={fmt.int(data.q3.raw_sum)}
              construction={`SELECT SUM(gross_amount)
FROM orders
WHERE order_date BETWEEN '${data.q3.start}' AND '${data.q3.end}'`}
            />
            <div className="grid border-y border-blue bg-surface lg:grid-cols-[minmax(240px,300px)_minmax(0,1fr)]">
              <div className="flex items-center gap-4 px-6 py-4 sm:px-8 lg:border-r lg:border-blue">
                <p className="tabular font-display text-[2.75rem] font-semibold leading-none text-blue">{Math.round(data.q3.overstatement)}×</p>
                <p className="max-w-[16ch] text-[0.9375rem] leading-tight text-ink-2">how far the raw sum overstates revenue</p>
              </div>
              <div className="relative hidden h-[76px] overflow-hidden lg:block" aria-hidden>
                <svg className="absolute inset-0 h-full w-full" preserveAspectRatio="none" viewBox="0 0 100 10">
                  {Array.from({ length: 34 }, (_, i) => (
                    <line key={i} x1={i * 3 - 10} y1={10} x2={i * 3} y2={0} stroke="var(--blue)" strokeWidth={0.18}
                      vectorEffect="non-scaling-stroke" opacity={i % 6 === 0 ? 1 : 0.28} />
                  ))}
                </svg>
              </div>
            </div>
            <FigureRow
              tone="governed"
              title="Governed by OSI"
              detail="net_revenue, defined once in the OSI file: completed orders, after discounts, in USD, without test accounts."
              figure={fmt.usd(data.q3.governed)}
              construction={`net_revenue =
  SUM(CASE WHEN NOT customers.is_test
      THEN orders.recognized_amount * fx_rates.usd_rate
      ELSE 0 END)`}
            />
          </section>
          <p className="mt-2 text-[0.8125rem] text-ink-3">Sample figures from synthetic demo data (12,000 orders, Jan 2025 – Dec 2026). Q3 2026 is 1 July to 30 September.</p>

          {/* What the raw sum gets wrong, one cell per trap. */}
          <section aria-labelledby="traps" className="mt-10">
            <h2 id="traps" className="font-display text-[1.5rem] font-semibold uppercase tracking-[0.01em]">Four traps in the data</h2>
            <p className="mt-1 max-w-[68ch] text-ink-2">The demo data is synthetic and built with the traps real sales data has. The OSI definition handles each one; a raw sum handles none.</p>
            <div className="mt-5 grid border-l border-t border-blue sm:grid-cols-2 xl:grid-cols-4">
              {data.traps.map((t) => {
                const Icon = TRAP_ICON[t.id as keyof typeof TRAP_ICON] ?? Ban;
                return (
                  <div key={t.id} className="border-b border-r border-blue bg-paper p-5">
                    <Icon className="h-6 w-6 text-blue" strokeWidth={1.75} aria-hidden />
                    <h3 className="mt-4 text-[1.0625rem] font-semibold text-ink">{t.label}</h3>
                    <p className="mt-1 text-ink-2">{t.detail}</p>
                    <p className="mt-4 border-t border-grid pt-3 font-mono text-[0.8125rem] text-blue-ink">{TRAP_FIX[t.id]}</p>
                  </div>
                );
              })}
            </div>
          </section>

          <div className="mt-10 grid gap-6 xl:grid-cols-[1.6fr_1fr]">
            <Panel title="Governed net revenue by quarter (USD)" bodyClassName="p-4 sm:p-6">
              <BarChart
                label="Net revenue by quarter"
                data={data.trend.map((r) => ({ label: quarterLabel(r.order_date_quarter), value: r.net_revenue }))}
                format={(v) => fmt.usd(v)}
                highlightLast
              />
              <p className="mt-2 text-[0.8125rem] text-ink-3">Q4 2026 runs to 15 December, the end of the synthetic data.</p>
            </Panel>

            <Panel title="The same definitions, carried across tools" bodyClassName="flex flex-col">
              <ProofRow href="/interchange" figure={`${data.proof.snowflake_osi.matching}/${data.proof.snowflake_osi.total}`}
                title="Snowflake → OSI" detail="metrics give identical numbers" />
              <ProofRow href="/interchange" figure={String(data.proof.snowflake_osi.round_trip_differences)}
                title="Round trip" detail="differences after Snowflake → OSI → Snowflake" />
              <ProofRow href="/conversion" figure={`${data.proof.dbt.matching}/${data.proof.dbt.total}`}
                title="Real dbt MetricFlow" detail={`values match OSI (dbt ${data.proof.dbt.dbt_version})`} />
            </Panel>
          </div>
        </>
      )}

      <NextSheet current="/" />
    </div>
  );
}

function ProofRow({ href, figure, title, detail }: { href: string; figure: string; title: string; detail: string }) {
  return (
    <Link href={href} className="group flex flex-1 items-center gap-5 border-b border-grid px-5 py-4 last:border-b-0 hover:bg-blue-tint">
      <span className="tabular w-28 shrink-0 font-display text-[2.25rem] font-semibold leading-none text-match">{figure}</span>
      <span className="min-w-0">
        <span className="block font-semibold text-ink group-hover:text-blue-ink">{title}</span>
        <span className="block text-ink-2">{detail}</span>
      </span>
      <Diagonal className="ml-auto h-5 w-5 shrink-0 text-blue opacity-0 transition-opacity group-hover:opacity-100" />
    </Link>
  );
}

function FigureRow({ tone, title, detail, figure, construction }: {
  tone: "raw" | "governed"; title: string; detail: string; figure: string; construction: string;
}) {
  const raw = tone === "raw";
  return (
    <div className={`grid lg:grid-cols-[minmax(240px,300px)_minmax(0,1fr)] ${raw ? "" : "bg-blue-tint"}`}>
      <div className="px-6 pt-6 sm:px-8 lg:border-r lg:border-blue lg:py-8">
        <h2 className={`text-[0.8125rem] font-semibold uppercase tracking-[0.12em] ${raw ? "text-wrong" : "text-blue-ink"}`}>{title}</h2>
        <p className="mt-2 text-ink-2">{detail}</p>
      </div>
      <div className="@container flex min-w-0 flex-col justify-center gap-4 px-6 pb-6 pt-3 sm:px-8 lg:py-8">
        <p className={`tabular whitespace-nowrap font-display text-[clamp(2.5rem,13.5cqi,6rem)] font-semibold leading-[0.88] tracking-[-0.02em] ${raw ? "text-ink" : "text-blue"}`}>
          {figure}
        </p>
        <pre className={`construction overflow-x-auto border px-3 py-2 font-mono text-[0.8125rem] text-ink ${raw ? "border-wrong/40 bg-wrong-tint" : "border-blue/40 bg-paper"}`}>
          {construction}
        </pre>
      </div>
    </div>
  );
}

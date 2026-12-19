"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useState } from "react";
import { RunTrace, runAgent, type Run } from "@/components/agent-run";
import { CodeView } from "@/components/code";
import { NextSheet } from "@/components/shell";
import { Button, Chip, Loading, Mark, Notice, SheetHeader, inputClass } from "@/components/ui";
import { postJSON, useApi } from "@/lib/api";
import type { NaiveResult } from "@/lib/types";

const QUESTIONS = [
  "What were total sales in Q3 2026?",
  "What was our revenue by region last quarter?",
  "How many orders did we have in 2026?",
  "What is our average order value in 2026?",
];

const GOVERNED_TRAPS = [
  { label: "Converts the four currencies to USD", how: "× fx_rates.usd_rate" },
  { label: "Leaves out returned and cancelled orders", how: "recognized_amount: completed only" },
  { label: "Subtracts discounts", how: "gross_amount − discount_amount" },
  { label: "Leaves out QA test accounts", how: "NOT customers.is_test" },
];

export default function CompareSheet() {
  const { data: status } = useApi<{ llm: { configured: boolean; model: string } }>("/api/status");
  const [q, setQ] = useState(QUESTIONS[0]);
  const [naive, setNaive] = useState<NaiveResult | null>(null);
  const [naiveErr, setNaiveErr] = useState<string | null>(null);
  const [gov, setGov] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async () => {
    if (!q.trim()) return;
    setBusy(true); setNaive(null); setNaiveErr(null); setGov(null);
    await Promise.all([
      postJSON<NaiveResult>("/api/naive", { question: q }).then(setNaive).catch((e: Error) => setNaiveErr(e.message)),
      runAgent(q, [], setGov),
    ]);
    setBusy(false);
  };

  const off = Boolean(status && !status.llm.configured);
  const missed = naive?.traps.filter((t) => !t.handled).length ?? 0;

  return (
    <div>
      <SheetHeader
        n="06"
        title="Same AI, two ways to answer"
        lede={<>The same Groq model gets the same question twice. On the left it writes SQL from table names alone, like most chat-with-your-data bots. On the right it must go through the OSI definitions.</>}
      />

      {off && <div className="mt-8"><Notice tone="warn">The AI isn’t connected: <span className="font-mono">GROQ_API_KEY</span> isn’t set on the server.</Notice></div>}

      <div className="mt-8 flex flex-col gap-3 border border-blue bg-paper p-4 sm:flex-row sm:items-center">
        <input value={q} onChange={(e) => setQ(e.target.value)} aria-label="Question for both" maxLength={500}
          className={`${inputClass} h-12 flex-1 text-[1rem]`} />
        <Button onClick={run} loading={busy} disabled={busy || off} className="h-12">Ask both</Button>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        {QUESTIONS.map((s) => <Chip key={s} active={s === q} onClick={() => setQ(s)}>{s}</Chip>)}
      </div>

      <div className="mt-6 grid border border-blue lg:grid-cols-2">
        <section aria-labelledby="naive-h" className="border-b border-blue bg-paper p-5 sm:p-6 lg:border-b-0 lg:border-r">
          <h2 id="naive-h" className="font-display text-[1.5rem] font-semibold uppercase text-wrong">Raw tables, no definitions</h2>
          <p className="mt-1 text-ink-2">Writes its own SQL from table and column names.</p>
          <div className="mt-5 space-y-5">
            {!naive && !naiveErr && !busy && <p className="dots py-10 text-center text-ink-3">Ask a question to compare.</p>}
            {busy && !naive && !naiveErr && <Loading label="Writing SQL from raw tables" />}
            {naiveErr && <p className="border border-wrong bg-wrong-tint px-3 py-2">{naiveErr}</p>}
            {naive && (
              <>
                <TrapList items={naive.traps.map((t) => ({ label: t.label, ok: t.handled }))} />
                {naive.error && <p className="border border-wrong bg-wrong-tint px-3 py-2">{naive.error}</p>}
                {naive.answer && <div className="prose-answer"><ReactMarkdown remarkPlugins={[remarkGfm]}>{naive.answer}</ReactMarkdown></div>}
                {naive.sql && <CodeView text={naive.sql} language="sql" maxHeight="16rem" className="border border-grid" label="Naive SQL" />}
                <p className="text-[0.8125rem] text-ink-3">Traps are judged from the SQL text, so treat them as a guide. The naive SQL changes from run to run.</p>
              </>
            )}
          </div>
        </section>

        <section aria-labelledby="gov-h" className="bg-blue-tint/50 p-5 sm:p-6">
          <h2 id="gov-h" className="font-display text-[1.5rem] font-semibold uppercase text-blue">Through OSI definitions</h2>
          <p className="mt-1 text-ink-2">Looks the words up, reads the definition, asks the compiler.</p>
          <div className="mt-5 space-y-5">
            {!gov && !busy && <p className="dots py-10 text-center text-ink-3">Ask a question to compare.</p>}
            {gov && (
              <>
                <TrapList items={GOVERNED_TRAPS.map((t) => ({ label: t.label, ok: true, how: t.how }))} />
                <RunTrace run={gov} compact />
              </>
            )}
          </div>
        </section>
      </div>
      {naive && gov?.answer && (
        <p className="mt-4 text-[1.0625rem] text-ink">
          {missed > 0
            ? <>The raw-table answer missed <strong>{missed} of 4</strong> traps. The governed answer can’t miss them: they are part of the definition.</>
            : <>This time the raw-table SQL caught every trap. Run it again: it writes new SQL each time, while the governed answer stays the same.</>}
        </p>
      )}
      <NextSheet current="/compare" />
    </div>
  );
}

function TrapList({ items }: { items: { label: string; ok: boolean; how?: string }[] }) {
  return (
    <ul className="grid gap-px border border-grid bg-grid sm:grid-cols-2">
      {items.map((t) => (
        <li key={t.label} className="bg-paper px-3 py-2.5">
          <Mark ok={t.ok} label={t.ok ? "Handled" : "Missed"} />
          <p className="mt-1 text-[0.875rem] text-ink">{t.label}</p>
          {t.how && <p className="font-mono text-[0.75rem] text-blue-ink">{t.how}</p>}
        </li>
      ))}
    </ul>
  );
}

"use client";

import { ArrowUp } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { RunTrace, runAgent, type Run } from "@/components/agent-run";
import { NextSheet } from "@/components/shell";
import { Button, Chip, Diagonal, Notice, SheetHeader, inputClass } from "@/components/ui";
import { useApi } from "@/lib/api";

const SUGGESTIONS = [
  "What was our revenue by region last quarter?",
  "How many active customers did we have in 2026, by segment?",
  "Which product category has the highest AOV on mobile?",
  "Show the monthly return rate for 2026.",
];

export default function AgentSheet() {
  const { data: status } = useApi<{ llm: { configured: boolean; model: string } }>("/api/status");
  const [runs, setRuns] = useState<Run[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [runs]);

  const ask = async (question: string) => {
    if (!question.trim() || busy) return;
    setBusy(true);
    setQ("");
    const history = runs.slice(-3).flatMap((r) => [
      { role: "user", content: r.question }, { role: "assistant", content: r.answer ?? "" }]);
    const idx = runs.length;
    await runAgent(question.trim(), history, (r) => setRuns((prev) => {
      const next = prev.slice(0, idx);
      next[idx] = r;
      return next;
    }));
    setBusy(false);
  };

  const off = Boolean(status && !status.llm.configured);

  return (
    <div>
      <SheetHeader
        n="05"
        title="An agent that cannot guess"
        lede={<>This AI agent never sees raw tables and never writes SQL. It can only look words up in the ontology, read definitions, and ask the compiler for governed numbers. Each step appears as it happens.</>}
      >
        {status?.llm.configured && <p className="text-[0.8125rem] text-ink-3">Groq · <span className="font-mono">{status.llm.model}</span></p>}
      </SheetHeader>

      {off && (
        <div className="mt-8"><Notice tone="warn">The AI isn’t connected: <span className="font-mono">GROQ_API_KEY</span> isn’t set on the server. Add it in the host’s environment settings and redeploy. Every other sheet works without it.</Notice></div>
      )}

      <div className="mt-8 border border-blue bg-paper">
        <div className="min-h-[340px] divide-y divide-blue/25">
          {runs.length === 0 && (
            <div className="dots flex min-h-[340px] flex-col items-center justify-center gap-5 p-8 text-center">
              <p className="max-w-[46ch] text-[1.0625rem] text-ink-2">Ask a business question in your own words. Try one of these:</p>
              <div className="flex max-w-3xl flex-wrap justify-center gap-2">
                {SUGGESTIONS.map((s) => <Chip key={s} onClick={() => ask(s)}>{s}</Chip>)}
              </div>
            </div>
          )}
          {runs.map((r, i) => (
            <article key={i} className="grid gap-4 p-5 sm:p-6 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.6fr)]">
              <div>
                <p className="text-[0.75rem] font-semibold uppercase tracking-[0.1em] text-ink-3">Question</p>
                <p className="mt-1 flex gap-2 text-[1.0625rem] font-medium leading-snug text-ink">
                  <Diagonal className="mt-1.5 h-4 w-4 shrink-0 text-blue" />{r.question}
                </p>
              </div>
              <RunTrace run={r} />
            </article>
          ))}
          <div ref={end} />
        </div>

        <form onSubmit={(e) => { e.preventDefault(); ask(q); }} className="flex gap-2 border-t border-blue p-3">
          <input value={q} onChange={(e) => setQ(e.target.value)} disabled={busy || off} maxLength={500}
            placeholder={off ? "AI not connected" : "Ask about revenue, orders, customers, returns…"}
            aria-label="Your question" className={`${inputClass} h-12 flex-1 text-[1rem]`} />
          <Button type="submit" disabled={busy || off || !q.trim()} loading={busy} className="h-12">
            <span className="flex items-center gap-2">Ask <ArrowUp className="h-4 w-4" aria-hidden /></span>
          </Button>
        </form>
      </div>
      {runs.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {SUGGESTIONS.filter((s) => !runs.some((r) => r.question === s)).map((s) => (
            <Chip key={s} onClick={() => ask(s)}>{s}</Chip>
          ))}
        </div>
      )}
      <NextSheet current="/agent" />
    </div>
  );
}

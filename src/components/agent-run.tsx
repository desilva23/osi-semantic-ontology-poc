"use client";

import { BookOpen, Database, List, LoaderCircle, Search } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useState } from "react";
import { postStream } from "@/lib/api";
import type { AgentEvent, AgentStep, Row } from "@/lib/types";
import { CodeView } from "./code";

export type Run = {
  question: string;
  steps: AgentStep[];
  thinking: boolean;
  answer: string | null;
  rows: Row[];
  error: string | null;
};

export async function runAgent(question: string, history: { role: string; content: string }[],
  onUpdate: (r: Run) => void): Promise<Run> {
  let run: Run = { question, steps: [], thinking: true, answer: null, rows: [], error: null };
  onUpdate(run);
  try {
    await postStream<AgentEvent>("/api/agent", { question, history }, (ev) => {
      if (ev.type === "thinking") run = { ...run, thinking: true };
      else if (ev.type === "step") run = { ...run, thinking: false, steps: [...run.steps, ev.step] };
      else if (ev.type === "done") run = { ...run, thinking: false, answer: ev.answer, rows: ev.rows, error: ev.error };
      else run = { ...run, thinking: false, error: ev.message };
      onUpdate(run);
    });
  } catch (e) {
    run = { ...run, thinking: false, error: (e as Error).message };
    onUpdate(run);
  }
  return run;
}

const TOOL_META: Record<string, { icon: typeof Search; verb: string }> = {
  search_glossary: { icon: Search, verb: "Looked up the word" },
  describe_metric: { icon: BookOpen, verb: "Read the definition of" },
  list_metrics: { icon: List, verb: "Listed the governed metrics" },
  list_dimensions: { icon: List, verb: "Listed the breakdowns" },
  query_metrics: { icon: Database, verb: "Queried" },
};

function stepSummary(s: AgentStep): { what: string; found: string } {
  const a = s.arguments as Record<string, unknown>;
  const r = s.result as Record<string, unknown>;
  if (r.error) return { what: String(a.name ?? a.term ?? ""), found: `error: ${String(r.error)}` };
  if (s.tool === "search_glossary") {
    const m = (r.matches as { name: string; kind: string }[] | undefined) ?? [];
    return { what: `“${String(a.term)}”`, found: m.length ? `→ ${m.slice(0, 3).map((x) => x.name).join(", ")}` : "→ no match" };
  }
  if (s.tool === "describe_metric") {
    const ex = (r.excludes as { class: string }[] | undefined)?.map((e) => e.class) ?? [];
    return { what: String(a.name), found: ex.length ? `leaves out ${ex.join(", ")}` : "" };
  }
  if (s.tool === "query_metrics") {
    const dims = (a.dimensions as string[] | undefined)?.join(", ");
    const range = a.start_date ? ` · ${String(a.start_date)} → ${String(a.end_date ?? "")}` : "";
    return { what: `${(a.metrics as string[]).join(", ")}${dims ? ` by ${dims}` : ""}${range}`, found: `→ ${String(r.row_count)} row(s)` };
  }
  return { what: "", found: "" };
}

export function RunTrace({ run, compact = false }: { run: Run; compact?: boolean }) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <div className="space-y-4">
      <ol className="border-l-2 border-blue">
        {run.steps.map((s, i) => {
          const meta = TOOL_META[s.tool] ?? { icon: List, verb: s.tool };
          const { what, found } = stepSummary(s);
          const Icon = meta.icon;
          return (
            <li key={i} className="relative py-2 pl-5" style={{ animation: "draw-in 360ms var(--ease-out)" }}>
              <span className="absolute -left-[7px] top-3.5 h-3 w-3 bg-blue" aria-hidden />
              <div className="flex flex-wrap items-baseline gap-x-2">
                <Icon className="h-4 w-4 translate-y-0.5 text-blue" aria-hidden />
                <span className="text-ink-2">{meta.verb}</span>
                <span className="font-mono text-[0.8125rem] text-ink">{what}</span>
                <span className="text-[0.875rem] text-match">{found}</span>
              </div>
              {s.sql && !compact && (
                <button type="button" onClick={() => setOpen(open === i ? null : i)} className="mt-1 text-[0.8125rem] font-medium text-blue-ink underline">
                  {open === i ? "Hide the SQL" : "Show the SQL it ran"}
                </button>
              )}
              {s.sql && open === i && <CodeView text={s.sql} language="sql" maxHeight="18rem" className="mt-2 border border-grid" label="SQL" />}
            </li>
          );
        })}
        {run.thinking && (
          <li className="flex items-center gap-2 py-2 pl-5 text-ink-3">
            <LoaderCircle className="h-4 w-4 animate-spin text-blue" aria-hidden />
            {run.steps.length ? "Deciding the next step…" : "Reading the question…"}
          </li>
        )}
      </ol>
      {run.error && <p className="border border-wrong bg-wrong-tint px-3 py-2 text-ink">{run.error}</p>}
      {run.answer && (
        <div className="prose-answer border-t border-blue pt-4">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{run.answer}</ReactMarkdown>
        </div>
      )}
    </div>
  );
}

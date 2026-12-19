"use client";

import { useEffect, useMemo, useRef } from "react";

export type Range = { start: number; end: number };

const SQL_WORDS =
  /\b(select|from|where|and|or|not|as|on|left|join|group|by|order|limit|case|when|then|else|end|sum|count|distinct|avg|min|max|nullif|with|in|is|null|cast|date_trunc|desc|asc|nulls|last|true|false)\b/gi;

function esc(s: string) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

/** Very small highlighter: keys, strings, comments and numbers. Enough to read, never a costume. */
function highlightLine(line: string, language: "yaml" | "sql"): string {
  if (language === "sql") {
    const comment = line.indexOf("--");
    const code = comment >= 0 ? line.slice(0, comment) : line;
    const rest = comment >= 0 ? line.slice(comment) : "";
    let html = esc(code)
      .replace(/('[^']*')/g, '<span class="text-match">$1</span>')
      .replace(SQL_WORDS, (w) => `<span class="text-blue-ink font-medium">${w}</span>`)
      .replace(/(\{\{[^}]*\}\})/g, '<span class="text-[#8a3ffc]">$1</span>');
    if (rest) html += `<span class="text-ink-3 italic">${esc(rest)}</span>`;
    return html;
  }
  const comment = line.match(/^(\s*)#.*/);
  if (comment) return `<span class="text-ink-3 italic">${esc(line)}</span>`;
  const m = line.match(/^(\s*-?\s*)([A-Za-z_][\w./-]*)(:)(.*)$/);
  if (!m) return esc(line).replace(/('[^']*'|"[^"]*")/g, '<span class="text-match">$1</span>');
  const [, lead, key, colon, value] = m;
  const v = esc(value)
    .replace(/('[^']*'|"[^"]*")/g, '<span class="text-match">$1</span>')
    .replace(/^(\s*)(-?\d[\d.,]*)$/, '$1<span class="text-[#b4461b]">$2</span>')
    .replace(/^(\s*)(true|false|null)$/, '$1<span class="text-[#b4461b]">$2</span>');
  return `${esc(lead)}<span class="text-blue-ink">${esc(key)}</span><span class="text-ink-3">${colon}</span>${v}`;
}

export function CodeView({ text, language = "yaml", highlights = [], focus = false, className = "", maxHeight = "28rem", label }: {
  text: string; language?: "yaml" | "sql"; highlights?: Range[]; focus?: boolean; className?: string;
  maxHeight?: string; label?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const lines = useMemo(() => text.replace(/\n$/, "").split("\n"), [text]);
  const html = useMemo(() => lines.map((l) => highlightLine(l, language)), [lines, language]);
  const lit = useMemo(() => {
    const set = new Set<number>();
    for (const h of highlights) for (let n = h.start; n <= h.end; n++) set.add(n);
    return set;
  }, [highlights]);
  const first = highlights.length ? Math.min(...highlights.map((h) => h.start)) : null;

  const moved = useRef(false);
  useEffect(() => {
    if (first === null || !ref.current) return;
    const row = ref.current.querySelector<HTMLElement>(`[data-line="${first}"]`);
    if (!row) return;
    // Jump on first show, glide on later changes; either way the focused lines end up in view.
    ref.current.scrollTo({ top: Math.max(0, row.offsetTop - 40), behavior: moved.current ? "smooth" : "auto" });
    moved.current = true;
  }, [first, text]);

  const dimOthers = focus && lit.size > 0;
  return (
    <div
      ref={ref}
      role="region"
      aria-label={label ?? "Code"}
      tabIndex={0}
      className={`relative overflow-auto bg-paper font-mono text-[0.8125rem] leading-[1.6] ${className}`}
      style={{ maxHeight }}
    >
      <table className="w-full border-collapse">
        <tbody>
          {html.map((h, idx) => {
            const n = idx + 1;
            const on = lit.has(n);
            return (
              <tr key={n} data-line={n} className={`transition-opacity duration-300 ${on ? "bg-blue-wash" : ""} ${dimOthers && !on ? "opacity-40" : ""}`}>
                <td className={`w-0 select-none whitespace-nowrap border-r-2 px-3 text-right align-top tabular ${on ? "border-blue bg-blue font-semibold text-white" : "border-grid text-ink-3"}`}>
                  {n}
                </td>
                <td className="whitespace-pre px-4 align-top text-ink" dangerouslySetInnerHTML={{ __html: h || " " }} />
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

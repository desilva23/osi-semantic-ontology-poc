"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, Menu, Presentation, X } from "lucide-react";
import { useEffect, useState } from "react";
import { SHEETS, sheetFor } from "@/lib/sheets";
import { ModesProvider, useModes } from "./modes";
import { Diagonal, Switch } from "./ui";

export function Shell({ children }: { children: React.ReactNode }) {
  return (
    <ModesProvider>
      <Frame>{children}</Frame>
    </ModesProvider>
  );
}

function Wordmark() {
  return (
    <Link href="/" className="flex items-center gap-2 font-display text-[1.25rem] font-semibold uppercase leading-none tracking-[0.02em] text-ink">
      <span className="text-blue">OSI</span>
      <Diagonal className="h-4 w-4 text-blue" />
      <span>Semantic</span>
    </Link>
  );
}

function SheetNav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Sheets">
      <ol className="flex flex-col">
        {SHEETS.map((s) => {
          const active = s.href === pathname;
          return (
            <li key={s.href}>
              <Link
                href={s.href}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={`group flex items-center gap-3 border-b border-grid px-5 py-3 transition-colors duration-150 ${
                  active ? "bg-blue text-white" : "text-ink-2 hover:bg-blue-tint hover:text-blue-ink"
                }`}
              >
                <span className={`tabular font-display text-[0.95rem] font-semibold ${active ? "text-white" : "text-blue"}`}>{s.n}</span>
                <span className="text-[0.875rem] font-medium">{s.short}</span>
                {active && <Diagonal className="ml-auto h-4 w-4 text-white" />}
              </Link>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
  const { construction, setConstruction, demo, setDemo } = useModes();
  const [menuOpen, setMenuOpen] = useState(false);
  const pathname = usePathname();
  const i = sheetFor(pathname);

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-[248px] shrink-0 flex-col border-r border-blue bg-paper lg:flex">
        <div className="flex h-16 items-center border-b border-blue px-5"><Wordmark /></div>
        <div className="flex-1 overflow-y-auto"><SheetNav /></div>
        <div className="border-t border-blue px-5 py-4 text-[0.8125rem] leading-snug text-ink-3">
          <p className="font-medium text-ink-2">retail_semantic_model</p>
          <p>OSI spec 0.3.0.dev0 (draft)</p>
          <p>Synthetic retail data</p>
        </div>
      </aside>

      {menuOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="flex w-[280px] flex-col border-r border-blue bg-paper">
            <div className="flex h-16 items-center justify-between border-b border-blue px-5">
              <Wordmark />
              <button type="button" onClick={() => setMenuOpen(false)} aria-label="Close menu" className="p-2 text-ink">
                <X className="h-5 w-5" />
              </button>
            </div>
            <SheetNav onNavigate={() => setMenuOpen(false)} />
          </div>
          <button type="button" aria-label="Close menu" className="flex-1 bg-ink/30" onClick={() => setMenuOpen(false)} />
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-40 flex h-16 items-center gap-4 border-b border-blue bg-paper/95 px-4 backdrop-blur-[2px] sm:px-6">
          <button type="button" onClick={() => setMenuOpen(true)} aria-label="Open menu" className="-ml-1 p-2 text-ink lg:hidden">
            <Menu className="h-5 w-5" />
          </button>
          <div className="lg:hidden"><Wordmark /></div>
          <p className="hidden min-w-0 truncate text-[0.875rem] text-ink-3 lg:block">
            <span className="tabular font-semibold text-blue">{SHEETS[i].n}</span>
            <span className="mx-2 text-grid-strong">/</span>
            <span className="text-ink-2">{SHEETS[i].title}</span>
            <span className="mx-3 text-grid-strong">·</span>
            <span className="font-mono text-[0.8125rem]">retail_semantic_model</span>
            <span className="ml-2">OSI 0.3.0.dev0 (draft)</span>
          </p>
          <div className="ml-auto flex items-center gap-5">
            <Switch checked={construction} onChange={setConstruction} label="Show construction" hideLabelOnSmall />
            <button
              type="button"
              onClick={() => setDemo(!demo)}
              aria-pressed={demo}
              className={`hidden h-9 items-center gap-2 border px-3 text-[0.8125rem] font-medium transition-colors sm:inline-flex ${
                demo ? "border-blue bg-blue text-white" : "border-ink-3 text-ink-2 hover:border-blue hover:text-blue"
              }`}
            >
              <Presentation className="h-4 w-4" aria-hidden />
              Demo mode
            </button>
          </div>
        </header>

        <p className="border-b border-blue/30 bg-paper px-4 py-1.5 text-[0.75rem] text-ink-3 lg:hidden">
          <span className="font-mono">retail_semantic_model</span> · OSI 0.3.0.dev0 (draft) · synthetic data
        </p>
        <main className={`grid-paper flex-1 px-4 py-8 sm:px-8 sm:py-10 ${demo ? "pb-40" : ""}`}>
          <div className="mx-auto w-full max-w-[1400px]">{children}</div>
        </main>
      </div>

      {demo && <DemoStrip index={i} onClose={() => setDemo(false)} />}
    </div>
  );
}

function DemoStrip({ index, onClose }: { index: number; onClose: () => void }) {
  const router = useRouter();
  const sheet = SHEETS[index];
  const prev = SHEETS[index - 1];
  const next = SHEETS[index + 1];

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select, [contenteditable]")) return;
      if (e.key === "ArrowRight" && next) router.push(next.href);
      if (e.key === "ArrowLeft" && prev) router.push(prev.href);
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router, next, prev, onClose]);

  return (
    <div role="region" aria-label="Presenter notes" className="fixed inset-x-0 bottom-0 z-50 border-t-2 border-blue bg-paper">
      <div className="mx-auto flex max-w-[1400px] items-center gap-6 px-4 py-4 sm:px-8 lg:pl-[calc(248px+2rem)]">
        <div className="hidden shrink-0 sm:block">
          <p className="tabular font-display text-[2.25rem] font-semibold leading-none text-blue">
            {sheet.n}<span className="text-[1rem] text-ink-3">/08</span>
          </p>
        </div>
        <p className="min-w-0 flex-1 text-[1.0625rem] leading-snug text-ink">{sheet.say}</p>
        <div className="flex shrink-0 items-center gap-2">
          <button type="button" disabled={!prev} onClick={() => prev && router.push(prev.href)} aria-label="Previous sheet"
            className="flex h-11 w-11 items-center justify-center border border-ink-3 text-ink transition-colors hover:border-blue hover:text-blue disabled:opacity-30">
            <ArrowLeft className="h-5 w-5" />
          </button>
          <button type="button" disabled={!next} onClick={() => next && router.push(next.href)}
            className="flex h-11 items-center gap-3 bg-blue px-4 font-display font-semibold uppercase tracking-[0.04em] text-white transition-colors hover:bg-blue-ink disabled:opacity-30">
            {next ? `Next: ${next.short}` : "End"} <ArrowRight className="h-5 w-5" />
          </button>
          <button type="button" onClick={onClose} aria-label="Leave demo mode" className="p-2 text-ink-3 hover:text-ink">
            <X className="h-5 w-5" />
          </button>
        </div>
      </div>
    </div>
  );
}

/** Bottom-of-sheet link to the next sheet, so the story never stalls outside Demo mode either. */
export function NextSheet({ current }: { current: string }) {
  const i = SHEETS.findIndex((s) => s.href === current);
  const next = SHEETS[i + 1];
  if (!next) return null;
  return (
    <div className="mt-12 flex justify-end border-t border-blue pt-6">
      <Link href={next.href} className="group inline-flex items-center gap-4 font-display text-[1.25rem] font-semibold uppercase tracking-[0.02em] text-ink hover:text-blue">
        <span className="tabular text-blue">{next.n}</span>
        Next: {next.title}
        <Diagonal className="h-6 w-6 text-blue transition-transform duration-300 group-hover:translate-x-1" />
      </Link>
    </div>
  );
}

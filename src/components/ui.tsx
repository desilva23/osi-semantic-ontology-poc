"use client";

import Link from "next/link";
import { Check, LoaderCircle, TriangleAlert, X } from "lucide-react";
import { useId } from "react";

/** The world's single mark: one 45° blue stroke that ends titles and primary actions. */
export function Diagonal({ className = "", strokeWidth = 2 }: { className?: string; strokeWidth?: number }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className={className} fill="none">
      <path d="M3 21 L21 3" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="square" />
    </svg>
  );
}

export function SheetHeader({ n, title, lede, children }: {
  n: string; title: string; lede: React.ReactNode; children?: React.ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-x-10 gap-y-4 border-b border-blue pb-5">
      <div className="min-w-0 max-w-5xl">
        <h1 className="grid grid-cols-[auto_1fr] items-baseline gap-x-4 font-display text-[clamp(1.875rem,3.2vw,2.75rem)] font-semibold uppercase leading-[0.95] tracking-[-0.01em] text-ink">
          <span className="tabular text-blue">{n}</span>
          <span className="text-balance">
            {title}
            <Diagonal className="ml-2 inline-block h-[0.8em] w-[0.8em] align-baseline text-blue" />
          </span>
        </h1>
        <p className="mt-3 max-w-[72ch] text-[1.0625rem] leading-relaxed text-ink-2">{lede}</p>
      </div>
      {children}
    </header>
  );
}

const buttonBase =
  "group inline-flex h-11 items-center gap-4 px-5 font-display text-[0.95rem] font-semibold uppercase tracking-[0.04em] transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-45";
const variants = {
  primary: "bg-blue text-white hover:bg-blue-ink",
  secondary: "border border-ink bg-paper text-ink hover:border-blue hover:text-blue",
  quiet: "border border-grid-strong bg-paper text-ink-2 hover:border-blue hover:text-blue",
};

export function Button({ variant = "primary", children, loading, className = "", ...rest }:
  React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof variants; loading?: boolean }) {
  return (
    <button {...rest} className={`${buttonBase} ${variants[variant]} ${className}`}>
      {loading ? <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden /> : null}
      <span>{children}</span>
      {variant !== "quiet" && <Diagonal className="h-4 w-4 transition-transform duration-300 group-hover:translate-x-0.5" />}
    </button>
  );
}

export function LinkButton({ href, variant = "primary", children, className = "" }: {
  href: string; variant?: keyof typeof variants; children: React.ReactNode; className?: string;
}) {
  return (
    <Link href={href} className={`${buttonBase} ${variants[variant]} ${className}`}>
      <span>{children}</span>
      <Diagonal className="h-4 w-4 transition-transform duration-300 group-hover:translate-x-0.5" />
    </Link>
  );
}

export function Switch({ checked, onChange, label, hideLabelOnSmall = false }: {
  checked: boolean; onChange: (v: boolean) => void; label: string; hideLabelOnSmall?: boolean;
}) {
  const id = useId();
  return (
    <label htmlFor={id} className="inline-flex cursor-pointer select-none items-center gap-2.5 text-[0.8125rem] font-medium text-ink-2">
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className={`relative h-[22px] w-10 border transition-colors duration-200 ${checked ? "border-blue bg-blue" : "border-ink-3 bg-paper"}`}
      >
        <span
          className={`absolute top-[3px] h-[14px] w-[14px] transition-all duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] ${checked ? "left-[21px] bg-white" : "left-[3px] bg-ink-3"}`}
        />
      </button>
      <span className={hideLabelOnSmall ? "hidden sm:inline" : ""}>{label}</span>
    </label>
  );
}

/** A cell of the grid: 1px blue rule, square corners, a small blue uppercase heading. */
export function Panel({ title, action, children, className = "", bodyClassName = "", tone = "paper", fill = true }: {
  title?: React.ReactNode; action?: React.ReactNode; children: React.ReactNode; className?: string;
  bodyClassName?: string; tone?: "paper" | "surface"; fill?: boolean;
}) {
  return (
    <section className={`flex min-w-0 flex-col border border-blue ${tone === "surface" ? "bg-surface" : "bg-paper"} ${className}`}>
      {(title || action) && (
        <div className="flex min-h-11 items-center justify-between gap-3 border-b border-blue/30 px-4 py-2">
          {title ? <h2 className="text-[0.75rem] font-semibold uppercase tracking-[0.12em] text-blue-ink">{title}</h2> : <span />}
          {action}
        </div>
      )}
      <div className={`min-w-0 ${fill ? "flex-1" : "flex-none"} ${bodyClassName}`}>{children}</div>
    </section>
  );
}

export function Chip({ children, active, onClick, title }: {
  children: React.ReactNode; active?: boolean; onClick?: () => void; title?: string;
}) {
  const cls = `inline-flex h-8 items-center gap-2 border px-3 text-[0.8125rem] transition-colors duration-150 ${
    active ? "border-blue bg-blue text-white" : "border-grid-strong bg-paper text-ink-2 hover:border-blue hover:text-blue"
  }`;
  return onClick ? (
    <button type="button" onClick={onClick} aria-pressed={active} title={title} className={cls}>{children}</button>
  ) : (
    <span className={cls} title={title}>{children}</span>
  );
}

export function Field({ label, children, className = "" }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <label className={`flex min-w-0 flex-col gap-1.5 ${className}`}>
      <span className="text-[0.75rem] font-semibold uppercase tracking-[0.1em] text-ink-3">{label}</span>
      {children}
    </label>
  );
}

export const inputClass =
  "h-10 w-full border border-ink-3 bg-paper px-3 text-[0.9375rem] text-ink transition-colors focus:border-blue focus:outline-none";

export function Mark({ ok, label }: { ok: boolean; label?: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 font-medium ${ok ? "text-match" : "text-wrong"}`}>
      <span className={`inline-flex h-5 w-5 items-center justify-center ${ok ? "bg-match" : "bg-wrong"} text-white`}>
        {ok ? <Check className="h-3.5 w-3.5" strokeWidth={3} aria-hidden /> : <X className="h-3.5 w-3.5" strokeWidth={3} aria-hidden />}
      </span>
      {label ?? (ok ? "Match" : "Differs")}
    </span>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex min-h-40 items-center justify-center gap-3 text-ink-3 dots" role="status">
      <LoaderCircle className="h-5 w-5 animate-spin text-blue" aria-hidden />
      <span>{label}…</span>
    </div>
  );
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-start gap-3 border border-wrong bg-wrong-tint px-4 py-3 text-ink">
      <TriangleAlert className="mt-0.5 h-5 w-5 shrink-0 text-wrong" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="font-medium">Couldn’t load this.</p>
        <p className="text-ink-2">{message}</p>
      </div>
      {onRetry && <Button variant="quiet" onClick={onRetry}>Try again</Button>}
    </div>
  );
}

export function Notice({ children, tone = "info" }: { children: React.ReactNode; tone?: "info" | "warn" }) {
  return (
    <div className={`flex items-start gap-3 border px-4 py-3 ${tone === "warn" ? "border-wrong/60 bg-wrong-tint" : "border-blue/40 bg-blue-tint"}`}>
      <Diagonal className={`mt-1 h-4 w-4 shrink-0 ${tone === "warn" ? "text-wrong" : "text-blue"}`} />
      <div className="min-w-0 text-ink-2">{children}</div>
    </div>
  );
}

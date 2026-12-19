"use client";

import { useEffect, useRef, useState } from "react";

type Datum = { label: string; value: number };

function niceMax(v: number) {
  if (v <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

function shortNum(v: number, format: (v: number) => string) {
  if (Math.abs(v) >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (Math.abs(v) >= 10_000) return `${Math.round(v / 1000)}k`;
  return format(v);
}

/** Measure the chart's real width so one SVG unit is one CSS pixel and text never shrinks. */
function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return { ref, w };
}

const FS = 14; // label size in real pixels

/** Bars sit on the grid: square, blue-ruled, value printed above when there is room. */
export function BarChart({ data, format, height = 280, highlightLast = false, label }: {
  data: Datum[]; format: (v: number) => string; height?: number; highlightLast?: boolean; label: string;
}) {
  const { ref, w } = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const W = Math.max(w, 280), H = height;
  const compact = W < 520;
  const padL = compact ? 44 : 60, padB = 34, padT = 26;
  const max = niceMax(Math.max(...data.map((d) => d.value), 0));
  const ticks = (compact ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1]).map((t) => t * max);
  const cw = (W - padL) / Math.max(data.length, 1);
  const bw = Math.min(cw * 0.62, 120);
  const y = (v: number) => padT + (H - padT - padB) * (1 - v / max);
  const labelEvery = Math.max(1, Math.ceil(data.length / Math.floor((W - padL) / 64)));
  const roomForValues = cw >= 96;

  return (
    <div ref={ref} className="w-full">
      {w > 0 && (
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} className="block">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={padL} x2={W} y1={y(t)} y2={y(t)} stroke="var(--grid-strong)" strokeWidth={1} />
              <text x={padL - 8} y={y(t) + 5} textAnchor="end" fontSize={FS - 1} fill="var(--ink-3)">{shortNum(t, format)}</text>
            </g>
          ))}
          {data.map((d, i) => {
            const x = padL + i * cw + (cw - bw) / 2;
            const on = hover === i || (highlightLast && i === data.length - 1 && hover === null);
            const showValue = (roomForValues && !compact) || hover === i || (on && !compact);
            return (
              <g key={d.label} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                <rect x={padL + i * cw} y={padT} width={cw} height={H - padT - padB} fill="transparent" />
                <rect x={x} y={y(d.value)} width={bw} height={Math.max(0, y(0) - y(d.value))}
                  fill={on ? "var(--blue)" : "var(--blue-wash)"} stroke="var(--blue)" strokeWidth={1}
                  style={{ transition: "fill 200ms" }} />
                {showValue && (
                  <text x={Math.min(Math.max(x + bw / 2, padL + 40), W - 40)} y={y(d.value) - 8} textAnchor="middle" fontSize={FS} fontWeight={600}
                    fill={on ? "var(--blue-ink)" : "var(--ink-2)"}>{format(d.value)}</text>
                )}
                {i % labelEvery === 0 && (
                  <text x={x + bw / 2} y={H - 10} textAnchor="middle" fontSize={FS - 1} fill="var(--ink-2)">{d.label}</text>
                )}
              </g>
            );
          })}
          <line x1={padL} x2={W} y1={y(0)} y2={y(0)} stroke="var(--ink)" strokeWidth={1.5} />
        </svg>
      )}
    </div>
  );
}

/** Time series as a blue line over the grid, with square points you can read on hover. */
export function LineChart({ data, format, height = 280, label }: {
  data: Datum[]; format: (v: number) => string; height?: number; label: string;
}) {
  const { ref, w } = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const W = Math.max(w, 280), H = height;
  const compact = W < 520;
  const padL = compact ? 44 : 60, padB = 34, padT = 30, padR = 18;
  const max = niceMax(Math.max(...data.map((d) => d.value), 0));
  const x = (i: number) => padL + (data.length <= 1 ? 0 : (i * (W - padL - padR)) / (data.length - 1));
  const y = (v: number) => padT + (H - padT - padB) * (1 - v / max);
  const path = data.map((d, i) => `${i ? "L" : "M"}${x(i)},${y(d.value)}`).join(" ");
  const ticks = (compact ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1]).map((t) => t * max);
  const every = Math.max(1, Math.ceil(data.length / Math.floor((W - padL) / 70)));

  return (
    <div ref={ref} className="w-full">
      {w > 0 && data.length > 0 && (
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} className="block">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={padL} x2={W - padR} y1={y(t)} y2={y(t)} stroke="var(--grid-strong)" strokeWidth={1} />
              <text x={padL - 8} y={y(t) + 5} textAnchor="end" fontSize={FS - 1} fill="var(--ink-3)">{shortNum(t, format)}</text>
            </g>
          ))}
          <path d={`${path} L${x(data.length - 1)},${y(0)} L${x(0)},${y(0)} Z`} fill="var(--blue-tint)" />
          <path d={path} fill="none" stroke="var(--blue)" strokeWidth={2.5} strokeLinejoin="miter" />
          {data.map((d, i) => (
            <g key={d.label} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={x(i) - 18} y={padT} width={36} height={H - padT - padB} fill="transparent" />
              <rect x={x(i) - 4} y={y(d.value) - 4} width={8} height={8} fill={hover === i ? "var(--blue)" : "var(--paper)"} stroke="var(--blue)" strokeWidth={2} />
              {i % every === 0 && <text x={x(i)} y={H - 10} textAnchor="middle" fontSize={FS - 1} fill="var(--ink-2)">{d.label}</text>}
              {hover === i && (
                <text x={x(i)} y={Math.max(16, y(d.value) - 12)} textAnchor={i > data.length * 0.7 ? "end" : i < data.length * 0.2 ? "start" : "middle"}
                  fontSize={FS} fontWeight={600} fill="var(--blue-ink)">
                  {d.label}: {format(d.value)}
                </text>
              )}
            </g>
          ))}
          <line x1={padL} x2={W - padR} y1={y(0)} y2={y(0)} stroke="var(--ink)" strokeWidth={1.5} />
        </svg>
      )}
    </div>
  );
}

export function quarterLabel(iso: string) {
  const d = new Date(iso + "T00:00:00Z");
  return `Q${Math.floor(d.getUTCMonth() / 3) + 1} ${String(d.getUTCFullYear()).slice(2)}`;
}

export function periodLabel(iso: string, grain: string | null) {
  const d = new Date(iso + "T00:00:00Z");
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  if (grain === "quarter") return quarterLabel(iso);
  if (grain === "year") return String(d.getUTCFullYear());
  if (grain === "month") return `${months[d.getUTCMonth()]} ${String(d.getUTCFullYear()).slice(2)}`;
  return iso;
}

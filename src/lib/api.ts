"use client";

import { useCallback, useEffect, useState } from "react";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function readError(res: Response): Promise<ApiError> {
  let message = `${res.status} ${res.statusText}`;
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") message = body.detail;
  } catch {
    /* keep the status text */
  }
  return new ApiError(res.status, message);
}

export async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) throw await readError(res);
  return res.json();
}

export async function postJSON<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw await readError(res);
  return res.json();
}

/** POST and read an NDJSON stream, calling onEvent for each line as it arrives. */
export async function postStream<E>(path: string, body: unknown, onEvent: (e: E) => void): Promise<void> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok || !res.body) throw await readError(res);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let nl: number;
    while ((nl = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, nl).trim();
      buffer = buffer.slice(nl + 1);
      if (line) onEvent(JSON.parse(line) as E);
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer) as E);
}

export function useApi<T>(path: string | null) {
  const [nonce, setNonce] = useState(0);
  const [state, setState] = useState<{ key: string; path: string; data: T | null; error: string | null } | null>(null);
  const key = `${path}#${nonce}`;

  useEffect(() => {
    if (!path) return;
    let live = true;
    getJSON<T>(path)
      .then((data) => live && setState({ key, path, data, error: null }))
      .catch((e: Error) => live && setState({ key, path, data: null, error: e.message }));
    return () => { live = false; };
  }, [path, key]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const samePath = state?.path === path;
  return {
    data: samePath ? state!.data : null,
    error: state?.key === key ? state.error : null,
    loading: Boolean(path) && state?.key !== key,
    reload,
  };
}

export const fmt = {
  usd: (v: number, digits = 0) =>
    v.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: digits, minimumFractionDigits: digits }),
  int: (v: number) => Math.round(v).toLocaleString("en-US"),
  num: (v: number, digits = 2) => v.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits }),
  pct: (v: number, digits = 1) => `${(v * 100).toFixed(digits)}%`,
};

/** Format a metric value by its name, the way the OSI model means it. */
export function formatMetric(name: string, v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  if (name.includes("rate")) return fmt.pct(v);
  if (["order_count", "active_customers", "units_sold", "returned_orders", "fulfilled_orders"].includes(name))
    return fmt.int(v);
  if (name.includes("revenue") || name.includes("bookings") || name.includes("value")) return fmt.usd(v, 2);
  return fmt.num(v);
}

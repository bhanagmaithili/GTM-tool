/** Period-over-period change, read the way the classic cards read it: ▲/▼ %, "New", or flat. */
export interface Delta {
  kind: "up" | "down" | "flat" | "new" | "none";
  /** Whole-number percentage change; null for "new" and "none". */
  pct: number | null;
  /** Up is good for most numbers; for stuck deals or costs it isn't. */
  good: boolean | null;
  text: string;
}

/** Below this, a percentage change is noise ("+100%" for 2 → 4), so the change shows as a count. */
export const SMALL_BASE = 10;

export function delta(current: number, previous: number | null | undefined, { upIsGood = true, money = false } = {}): Delta {
  if (previous === null || previous === undefined) return { kind: "none", pct: null, good: null, text: "" };
  if (!money && previous < SMALL_BASE) {
    const change = current - previous;
    if (change === 0) return { kind: "flat", pct: 0, good: null, text: "±0" };
    return { kind: change > 0 ? "up" : "down", pct: null, good: change > 0 === upIsGood, text: `${change > 0 ? "+" : "−"}${Math.abs(change)}` };
  }
  if (previous === 0) {
    return current === 0 ? { kind: "flat", pct: 0, good: null, text: "0%" } : { kind: "new", pct: null, good: upIsGood, text: "New" };
  }
  const pct = Math.round(((current - previous) / previous) * 100);
  if (pct === 0) return { kind: "flat", pct: 0, good: null, text: "0%" };
  const up = pct > 0;
  return { kind: up ? "up" : "down", pct, good: up === upIsGood, text: `${up ? "▲" : "▼"} ${Math.abs(pct)}%` };
}

/** "$4.1M", "$31K", "$950": money at a glance, the full figure in tooltips and tables. */
export function compactMoney(value: number, currency = "USD"): string {
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    currencyDisplay: "narrowSymbol",
    notation: "compact",
    maximumFractionDigits: value >= 1_000_000 ? 1 : 0,
  }).format(value);
}

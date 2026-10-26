import { formatCurrencyAmount, getCurrencyOption } from "../../lib/currencies";

/**
 * Deal values summed per currency. Pipeline columns, the weighted summary
 * tiles and their tooltips used to add raw `value`s across currencies and
 * print the sum as USD, so ₹40,00,000 plus $50,000 showed as "$4,050,000".
 * There is no exchange-rate source to convert with, so totals stay per
 * currency and the UI lists them side by side.
 */
export type CurrencyTotal = { code: string; total: number; count: number };

type Valued = { value?: number | string | null; currency_code?: string | null };

/**
 * Sum `value × weight(deal)` per currency. Deals with no currency are USD —
 * the default the create form and formatCurrencyAmount use. Deals with no
 * value are skipped. Sorted with the currency carrying the most deals first
 * (the "dominant" one), ties broken by code so the order is stable.
 */
export function totalsByCurrency<T extends Valued>(deals: T[], weight: (deal: T) => number = () => 1): CurrencyTotal[] {
  const byCode = new Map<string, CurrencyTotal>();
  for (const deal of deals) {
    if (deal.value == null || deal.value === "") continue;
    const amount = Number(deal.value);
    if (!Number.isFinite(amount)) continue;
    const factor = weight(deal);
    if (!Number.isFinite(factor)) continue;
    const code = (deal.currency_code || "USD").toUpperCase();
    const entry = byCode.get(code) ?? { code, total: 0, count: 0 };
    entry.total += amount * factor;
    entry.count += 1;
    byCode.set(code, entry);
  }
  return Array.from(byCode.values()).sort((a, b) => b.count - a.count || a.code.localeCompare(b.code));
}

/** "$1.2M", "₹410k", "CHF 950" — the compact style the weighted tiles use. */
export function compactCurrencyAmount(value: number, code: string): string {
  const { symbol } = getCurrencyOption(code);
  // Letter symbols (CHF, AED, kr) read as part of the number without a gap.
  const prefix = /[A-Za-z]$/.test(symbol) ? `${symbol} ` : symbol;
  if (!Number.isFinite(value)) return `${prefix}0`;
  const sign = value < 0 ? "-" : "";
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `${sign}${prefix}${(abs / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  if (abs >= 1_000) return `${sign}${prefix}${(abs / 1_000).toFixed(1).replace(/\.0$/, "")}k`;
  return `${sign}${prefix}${Math.round(abs)}`;
}

/**
 * Display text for per-currency totals. One currency prints as before; more
 * than one prints "$1.2M + ₹40k", capped at `max` entries with "+ N more",
 * and `title` always carries the full breakdown for a tooltip.
 */
export function formatCurrencyTotals(
  totals: CurrencyTotal[],
  { compact = false, max = 2 }: { compact?: boolean; max?: number } = {},
): { text: string; title: string } {
  if (totals.length === 0) {
    const zero = compact ? compactCurrencyAmount(0, "USD") : formatCurrencyAmount(0, "USD");
    return { text: zero, title: zero };
  }
  // Several currencies never fit a column header at full precision.
  const useCompact = compact || totals.length > 1;
  const format = (entry: CurrencyTotal) =>
    useCompact ? compactCurrencyAmount(entry.total, entry.code) : formatCurrencyAmount(entry.total, entry.code);
  const parts = totals.map(format);
  const shown = parts.slice(0, max);
  const hidden = parts.length - shown.length;
  return {
    text: hidden > 0 ? `${shown.join(" + ")} + ${hidden} more` : shown.join(" + "),
    title: totals.map((entry) => `${formatCurrencyAmount(entry.total, entry.code)} (${entry.count} deal${entry.count === 1 ? "" : "s"})`).join(" + "),
  };
}

export function hasPositiveTotal(totals: CurrencyTotal[]): boolean {
  return totals.some((entry) => entry.total > 0);
}

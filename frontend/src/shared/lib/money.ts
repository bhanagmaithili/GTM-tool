/*
 * Money in a deal's own currency. Totals stay per currency and are never
 * converted: there's no exchange-rate source, so "$1.2M + ₹40L" is the honest
 * answer, and the tooltip carries the full amounts.
 */

export const CURRENCIES: { code: string; label: string; popular?: boolean }[] = [
  { code: "USD", label: "US Dollar", popular: true },
  { code: "INR", label: "Indian Rupee", popular: true },
  { code: "EUR", label: "Euro", popular: true },
  { code: "GBP", label: "British Pound", popular: true },
  { code: "SGD", label: "Singapore Dollar", popular: true },
  { code: "AUD", label: "Australian Dollar", popular: true },
  { code: "AED", label: "UAE Dirham" },
  { code: "BRL", label: "Brazilian Real" },
  { code: "CAD", label: "Canadian Dollar" },
  { code: "CHF", label: "Swiss Franc" },
  { code: "CNY", label: "Chinese Yuan" },
  { code: "HKD", label: "Hong Kong Dollar" },
  { code: "JPY", label: "Japanese Yen" },
  { code: "KRW", label: "South Korean Won" },
  { code: "MXN", label: "Mexican Peso" },
  { code: "MYR", label: "Malaysian Ringgit" },
  { code: "NZD", label: "New Zealand Dollar" },
  { code: "PHP", label: "Philippine Peso" },
  { code: "SEK", label: "Swedish Krona" },
  { code: "ZAR", label: "South African Rand" },
];

export interface CurrencyTotal {
  currency: string;
  total: number;
  count: number;
}

function format(value: number, currency: string, compact: boolean): string {
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency,
      // "$" rather than "US$": the code is never ambiguous on a deal.
      currencyDisplay: "narrowSymbol",
      maximumFractionDigits: compact ? 1 : 0,
      ...(compact ? { notation: "compact" as const } : {}),
    }).format(value);
  } catch {
    // Not an ISO code: show it as a prefix.
    return `${currency} ${new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 }).format(value)}`;
  }
}

/** "$45,000" in the deal's currency, whole units. */
export function money(value: number | null | undefined, currency = "USD"): string {
  return value === null || value === undefined ? "—" : format(value, currency, false);
}

/** "$45K", "₹4M": for cards, column totals and tiles. */
export function compactMoney(value: number, currency = "USD"): string {
  return format(value, currency, true);
}

/** Sum value × weight per currency; the currency with most deals first. Deals without a value are skipped. */
export function totalsByCurrency<T extends { value: number | null; currency: string }>(items: T[], weight: (item: T) => number = () => 1): CurrencyTotal[] {
  const byCode = new Map<string, CurrencyTotal>();
  for (const item of items) {
    if (item.value === null || !Number.isFinite(item.value)) continue;
    const code = (item.currency || "USD").toUpperCase();
    const entry = byCode.get(code) ?? { currency: code, total: 0, count: 0 };
    entry.total += item.value * weight(item);
    entry.count += 1;
    byCode.set(code, entry);
  }
  return [...byCode.values()].sort((a, b) => b.count - a.count || a.currency.localeCompare(b.currency));
}

/** "$1.2M + ₹40K + 1 more", with every amount in full for a tooltip. */
export function describeTotals(totals: CurrencyTotal[], max = 2): { text: string; title: string } {
  if (totals.length === 0) return { text: compactMoney(0), title: money(0) };
  const parts = totals.map((entry) => compactMoney(entry.total, entry.currency));
  const shown = parts.slice(0, max);
  const hidden = parts.length - shown.length;
  return {
    text: hidden > 0 ? `${shown.join(" + ")} + ${hidden} more` : shown.join(" + "),
    title: totals.map((entry) => `${money(entry.total, entry.currency)} (${entry.count} deal${entry.count === 1 ? "" : "s"})`).join(" + "),
  };
}

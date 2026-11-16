import type { SpendAmount } from "@/shared/api/generated/model";

/** An amount in its own currency; any three-letter code reads, nothing is converted. Whole amounts drop the decimals, anything with cents keeps both. */
export function moneyText(amount: number, currency: string): string {
  const options = { minimumFractionDigits: Number.isInteger(amount) ? 0 : 2, maximumFractionDigits: 2 };
  try {
    return new Intl.NumberFormat("en", { style: "currency", currency, currencyDisplay: "code", ...options }).format(amount).replace(/[\u00a0]/g, " ");
  } catch {
    return `${currency} ${amount.toLocaleString("en", options)}`;
  }
}

/** "GBP 800 · USD 1,200.50": one figure per currency, never added together. */
export function totalsText(totals: SpendAmount[] | undefined): string {
  return (totals ?? []).map((t) => moneyText(t.amount_cents / 100, t.currency)).join(" · ");
}

/** Three letters, A to Z, as the server checks it. */
export const isCurrencyCode = (value: string) => /^[A-Za-z]{3}$/.test(value.trim());

/** Money text to a plain decimal string with at most two places; null when it isn't a positive amount. */
export function cleanAmount(text: string): string | null {
  const clean = text.replace(/[, ]/g, "").trim();
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return null;
  return Number(clean) > 0 ? clean : null;
}

import { compactMoney } from "@/features/analytics/charts/delta";

/** "$1.18M", not "$1.2M": the Partnerships target is $1.18M, so a million and over keeps two decimals. */
export function partnerMoney(value: number): string {
  return Math.abs(value) >= 1_000_000 ? `$${Number((value / 1_000_000).toFixed(2))}M` : compactMoney(value);
}

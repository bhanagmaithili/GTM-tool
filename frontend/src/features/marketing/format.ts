import { formatNumber } from "@/shared/lib/format";

/** "45 min", "6 h", "2.5 days": how long sales took to reach a lead. */
export function duration(hours: number | null | undefined): string {
  if (hours === null || hours === undefined) return "—";
  if (hours < 1) return `${Math.max(1, Math.round(hours * 60))} min`;
  if (hours < 48) return `${Math.round(hours)} h`;
  const days = hours / 24;
  return `${days < 10 ? days.toFixed(1).replace(/\.0$/, "") : formatNumber(Math.round(days))} days`;
}

export function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : `${value % 1 ? value.toFixed(1) : value}%`;
}

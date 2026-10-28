import type { FirstMeetingStatus, Measure } from "@/shared/api/generated/model";
import type { TagColor } from "@/shared/ui";
import { formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";

export const STATUS: Record<FirstMeetingStatus, { label: string; color: TagColor; hint: string }> = {
  qualified: { label: "Qualified", color: "green", hint: "The AE marked it qualified." },
  converted: { label: "Became a POC", color: "green", hint: "Never marked, but its deal reached a POC, so it counts." },
  not_qualified: { label: "Not qualified", color: "gray", hint: "The AE marked it not qualified. The account's next meeting can still qualify." },
  no_show: { label: "No-show", color: "red", hint: "They didn't join; it earns nothing." },
  waiting: { label: "Waiting on the AE", color: "amber", hint: "The AE hasn't marked it yet." },
  lapsed: { label: "Not marked in time", color: "red", hint: "Nobody marked it before the cutoff, so it earns nothing." },
};

/** A measure's value as it reads: money, a percent, a multiple, or a count. */
export function show(value: number, unit: Measure["unit"]): string {
  if (unit === "usd") return money(value, "USD");
  if (unit === "percent") return `${formatNumber(Math.round(value))}%`;
  if (unit === "ratio") return `${value.toFixed(1)}×`;
  return formatNumber(value);
}

/** Green at the line, amber at most of the way, red below. */
export function tone(percent: number | null | undefined, line = 100): "success" | "warning" | "danger" | "muted" {
  if (percent === null || percent === undefined) return "muted";
  if (percent >= line) return "success";
  return percent >= line * 0.7 ? "warning" : "danger";
}

export function percentText(percent: number | null | undefined): string {
  return percent === null || percent === undefined ? "–" : `${formatNumber(Math.round(percent))}%`;
}

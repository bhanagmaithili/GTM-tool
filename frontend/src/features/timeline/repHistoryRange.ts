// Days are the workspace's (Pacific), as the server reads them.
const ZONE = "America/Los_Angeles";

export type Range = "today" | "7d" | "30d" | "quarter" | "custom";

export const RANGES: { value: Range; label: string }[] = [
  { value: "today", label: "Today" },
  { value: "7d", label: "Last 7 days" },
  { value: "30d", label: "Last 30 days" },
  { value: "quarter", label: "This quarter" },
  { value: "custom", label: "Custom" },
];

/** YYYY-MM-DD of a moment, in the workspace's zone. */
export function dayOf(moment: Date): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: ZONE, year: "numeric", month: "2-digit", day: "2-digit" }).format(moment);
}

function back(day: string, days: number): string {
  const [year, month, date] = day.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, date - days)).toISOString().slice(0, 10);
}

/** The first and last day a range covers; open-ended at the end, so today's latest shows. */
export function rangeDays(range: Range, from: string | null, to: string | null, now: Date = new Date()): { from: string | null; to: string | null } {
  const today = dayOf(now);
  if (range === "today") return { from: today, to: null };
  if (range === "7d") return { from: back(today, 6), to: null };
  if (range === "quarter") {
    const [year, month] = today.split("-").map(Number);
    const first = Math.floor((month - 1) / 3) * 3 + 1;
    return { from: `${year}-${String(first).padStart(2, "0")}-01`, to: null };
  }
  if (range === "custom") return { from: from || null, to: to || null };
  return { from: back(today, 29), to: null };
}

// Days are the workspace's (Pacific), as the server reads them.
const ZONE = "America/Los_Angeles";

export type Range = "today" | "3d" | "7d" | "all" | "custom";

// Rakesh's list: Today by default, Last 3 days, 1 week, All time.
export const RANGES: { value: Range; label: string }[] = [
  { value: "today", label: "Today" },
  { value: "3d", label: "Last 3 days" },
  { value: "7d", label: "1 week" },
  { value: "all", label: "All time" },
  { value: "custom", label: "Custom" },
];

export const DEFAULT_RANGE: Range = "today";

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
  if (range === "3d") return { from: back(today, 2), to: null };
  if (range === "7d") return { from: back(today, 6), to: null };
  if (range === "all") return { from: null, to: null };
  if (range === "custom") return { from: from || null, to: to || null };
  return { from: today, to: null };
}

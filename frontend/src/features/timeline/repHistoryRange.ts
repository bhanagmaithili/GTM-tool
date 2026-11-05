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

const LAST_DAYS: Partial<Record<Range, number>> = { today: 1, "3d": 3, "7d": 7 };

/** What to ask the server for. Today and the last few days are counted there, in the workspace's own days. */
export function rangeParams(range: Range, from: string | null, to: string | null): { last_days?: number; from?: string; to?: string } {
  if (range === "custom") return { from: from || undefined, to: to || undefined };
  const days = LAST_DAYS[range];
  return days ? { last_days: days } : {};
}

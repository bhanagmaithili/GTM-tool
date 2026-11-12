/** When a meeting is, in the rep's own words and clock. */

export type Phase = "later" | "soon" | "live" | "ended" | "undated";

/** Join opens ten minutes early; a meeting counts as live for an hour after it starts. */
export const JOIN_EARLY_MS = 10 * 60_000;
export const LIVE_MS = 60 * 60_000;
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

export function phaseOf(at: string | null | undefined, now: Date): Phase {
  if (!at) return "undated";
  const delta = new Date(at).getTime() - now.getTime();
  if (delta > JOIN_EARLY_MS) return "later";
  if (delta > 0) return "soon";
  return -delta < LIVE_MS ? "live" : "ended";
}

/** "in 12 min", "in 3h", "in 2 days", "started 5 min ago", "3h ago", "2 days ago". */
export function countdown(at: string | null | undefined, now: Date): string {
  if (!at) return "No date set";
  const delta = new Date(at).getTime() - now.getTime();
  const abs = Math.abs(delta);
  const span = abs < HOUR ? `${Math.max(1, Math.round(abs / MINUTE))} min` : abs < DAY ? `${Math.round(abs / HOUR)}h` : `${Math.round(abs / DAY)} ${Math.round(abs / DAY) === 1 ? "day" : "days"}`;
  if (delta >= 0) return delta < MINUTE ? "starting now" : `in ${span}`;
  return -delta < LIVE_MS ? `started ${span} ago` : `${span} ago`;
}

/**
 * Every clock and day below takes the zone to read it in (an IANA name such as "America/Los_Angeles"). Left out, it is the
 * browser's own, as before.
 */
export function timeOf(at: string, zone?: string): string {
  return new Date(at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone: zone });
}

/** "PST", "GMT+5:30": the zone's short name at that moment, so a time can say which clock it is on. */
export function zoneName(at: string | Date, zone?: string): string {
  const part = new Intl.DateTimeFormat(undefined, { timeZoneName: "short", timeZone: zone }).formatToParts(new Date(at)).find((p) => p.type === "timeZoneName");
  return part?.value ?? "";
}

/** The calendar day an instant falls on in the zone, as a number comparable across days. */
function dayNumber(at: Date, zone?: string): number {
  const parts = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: zone }).format(at).split("-").map(Number);
  return Date.UTC(parts[0], parts[1] - 1, parts[2]);
}

/** "Today", "Tomorrow", "Yesterday", else "Wed 29 Oct". */
export function dayLabel(at: string, now: Date, zone?: string): string {
  const days = Math.round((dayNumber(new Date(at), zone) - dayNumber(now, zone)) / DAY);
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days === -1) return "Yesterday";
  return new Date(at).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", timeZone: zone });
}

export interface DayGroup<T> {
  key: string;
  label: string;
  items: T[];
}

/** Meetings under a heading per day in the zone, in the order given; undated ones last. */
export function groupByDay<T extends { scheduled_at: string | null }>(items: T[], now: Date, zone?: string): DayGroup<T>[] {
  const groups: DayGroup<T>[] = [];
  for (const item of items) {
    const key = item.scheduled_at ? String(dayNumber(new Date(item.scheduled_at), zone)) : "undated";
    const last = groups[groups.length - 1];
    if (last?.key === key) last.items.push(item);
    else groups.push({ key, label: item.scheduled_at ? dayLabel(item.scheduled_at, now, zone) : "No date set", items: [item] });
  }
  return groups;
}

/** A datetime-local input value in the rep's time zone. */
export function toLocalInput(at: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}T${pad(at.getHours())}:${pad(at.getMinutes())}`;
}

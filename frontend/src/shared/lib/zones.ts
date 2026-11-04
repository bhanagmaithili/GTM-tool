/** Where someone is, as a rep reads it: "US Eastern (New York)". The groups match the Prospects filter's (gtm/modules/prospects/zones.py). */
const EXACT: Record<string, string> = {
  "America/Los_Angeles": "US Pacific", "US/Pacific": "US Pacific", "America/Phoenix": "US Mountain", "America/Denver": "US Mountain", "America/Boise": "US Mountain", "US/Mountain": "US Mountain",
  "America/Chicago": "US Central", "US/Central": "US Central", "America/New_York": "US Eastern", "America/Detroit": "US Eastern", "US/Eastern": "US Eastern",
  "Europe/London": "UK", "Europe/Dublin": "Ireland", "Asia/Kolkata": "India", "Asia/Calcutta": "India",
}; // prettier-ignore

export const WORK_STARTS = 8 * 60;
export const WORK_ENDS = 17 * 60 + 30;

function valid(zone: string | null | undefined): zone is string {
  if (!zone) return false;
  try {
    new Intl.DateTimeFormat(undefined, { timeZone: zone });
    return true;
  } catch {
    return false;
  }
}

export function regionOf(zone: string): string {
  if (EXACT[zone]) return EXACT[zone];
  if (zone.startsWith("America/Indiana/") || zone.startsWith("America/Kentucky/")) return "US Eastern";
  if (zone.startsWith("America/North_Dakota/")) return "US Central";
  return zone.split("/")[0].replace(/_/g, " ");
}

export function placeOf(zone: string): string {
  return zone.split("/").pop()?.replace(/_/g, " ") ?? zone;
}

export interface TheirClock {
  /** "4:12 pm Tue" */
  time: string;
  /** "US Eastern (New York)" */
  where: string;
  /** "US Eastern" */
  region: string;
  /** Outside 08:00 to 17:30 there, or a weekend. */
  afterHours: boolean;
}

/** What time it is for them, or null when their zone isn't one. */
export function theirClock(zone: string | null | undefined, at: Date = new Date(), withDay = true): TheirClock | null {
  if (!valid(zone)) return null;
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: zone, weekday: "short", hour: "numeric", minute: "numeric", hourCycle: "h23" }).formatToParts(at).map((part) => [part.type, part.value]));
  const minutes = Number(parts.hour) * 60 + Number(parts.minute);
  const weekend = parts.weekday === "Sat" || parts.weekday === "Sun";
  const clock = at.toLocaleTimeString("en-US", { timeZone: zone, hour: "numeric", minute: "2-digit", hour12: true }).toLowerCase();
  const region = regionOf(zone);
  return { time: withDay ? `${clock} ${parts.weekday}` : clock, where: `${region} (${placeOf(zone)})`, region, afterHours: weekend || minutes < WORK_STARTS || minutes >= WORK_ENDS };
}

/** In their working hours by a zone we can trust (spec 53.6). A default guess ("fallback") is unknown: never in or out of hours. */
export function inTheirHours(zone: string | null | undefined, source: string | null | undefined, at: Date = new Date()): boolean {
  if (source === "fallback") return false;
  const clock = theirClock(zone, at);
  return clock !== null && !clock.afterHours;
}

/**
 * A calling run's order: people known to be in their hours first, then everyone else as they were. Nobody is dropped,
 * unknown time zones included (Rakesh, 4 Nov: unknown never blocks a call).
 */
export function hoursFirst<T>(rows: T[], zoneOf: (row: T) => { timezone?: string | null; timezone_source?: string | null } | null | undefined, at: Date = new Date()): T[] {
  const known = rows.filter((row) => inTheirHours(zoneOf(row)?.timezone, zoneOf(row)?.timezone_source, at));
  return known.length ? [...known, ...rows.filter((row) => !known.includes(row))] : rows;
}

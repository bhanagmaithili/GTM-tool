/** The server stores times in UTC and sends them with no offset ("2026-11-18T05:00:00"), which a browser reads as ITS OWN
 * zone, so every time on Review & send came out hours off. Add the missing "Z" before the shared formatters read it. A
 * plain day, or a time that already says its offset, passes through unchanged. */
const NO_OFFSET = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/;

export function utc<T extends string | null | undefined>(value: T): T | string {
  return typeof value === "string" && NO_OFFSET.test(value) ? `${value}Z` : value;
}

/** The team's zone, named IST: what a time is shown in when nothing better is known (no work zone chosen and a browser that says UTC). Never bare UTC. */
export const TEAM_ZONE = "Asia/Kolkata";
const UTC_NAMES = new Set(["UTC", "Etc/UTC", "Etc/GMT", "GMT", "Z", ""]);
let chosen: string | null = null;

function usable(zone: string | null | undefined): zone is string {
  if (!zone) return false;
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: zone });
    return true;
  } catch {
    return false;
  }
}

/** The person's own work zone (Settings > Work time zone, users.work_timezone), when they set one. useViewerZone sets it. */
export function setViewerZone(zone: string | null | undefined): void {
  chosen = usable(zone) ? zone : null;
}

/** The zone times are shown in: the person's chosen work zone, else the browser's own zone, else (a browser that says UTC, or none) IST. Never a bare UTC. */
export function viewerZone(): string {
  if (chosen) return chosen;
  try {
    const own = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return usable(own) && !UTC_NAMES.has(own) ? own : TEAM_ZONE;
  } catch {
    return TEAM_ZONE;
  }
}

/** The short name of the zone for a given moment: "IST" in India (Intl would say "GMT+5:30"), otherwise whatever Intl gives ("PST", "GMT+1", ...). */
export function zoneLabel(at: Date, zone: string = viewerZone()): string {
  if (zone === "Asia/Kolkata" || zone === "Asia/Calcutta") return "IST";
  try {
    const part = new Intl.DateTimeFormat("en-US", { timeZone: zone, timeZoneName: "short" }).formatToParts(at).find((p) => p.type === "timeZoneName");
    return part?.value ?? "";
  } catch {
    return "";
  }
}

/** A stored time as a clock time in the viewer's zone, the zone named, e.g. "18 Nov, 10:30 am IST". "—" when there is no time. */
export function stamp(value: string | null | undefined): string {
  const date = typeof value === "string" ? new Date(utc(value) as string) : null;
  if (!date || Number.isNaN(date.getTime())) return "—";
  const zone = viewerZone();
  const shown = date.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: zone });
  return `${shown} ${zoneLabel(date, zone)}`.trim();
}

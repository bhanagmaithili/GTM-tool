import { formatDateTime } from "@/shared/lib/format";

/** The server stores times in UTC and sends them with no offset ("2026-11-18T05:00:00"), which a browser reads as ITS OWN
 * zone, so every time on Review & send came out hours off. Add the missing "Z" before the shared formatters read it. A
 * plain day, or a time that already says its offset, passes through unchanged. */
const NO_OFFSET = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/;

export function utc<T extends string | null | undefined>(value: T): T | string {
  return typeof value === "string" && NO_OFFSET.test(value) ? `${value}Z` : value;
}

/** The short name of the reader's zone for a given moment: "IST" in India (Intl would say "GMT+5:30"), otherwise whatever
 * Intl gives ("PST", "GMT+1", ...). Empty when the zone can't be read. */
export function zoneLabel(at: Date): string {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (zone === "Asia/Kolkata" || zone === "Asia/Calcutta") return "IST";
    const part = new Intl.DateTimeFormat("en-US", { timeZoneName: "short" }).formatToParts(at).find((p) => p.type === "timeZoneName");
    return part?.value ?? "";
  } catch {
    return "";
  }
}

/** A stored time as the reader's local clock time with its zone, e.g. "18 Nov, 10:30 am IST". "—" when there is no time. */
export function stamp(value: string | null | undefined): string {
  const shown = formatDateTime(utc(value));
  const date = typeof value === "string" ? new Date(utc(value) as string) : null;
  if (!date || Number.isNaN(date.getTime())) return shown;
  const zone = zoneLabel(date);
  return zone ? `${shown} ${zone}` : shown;
}

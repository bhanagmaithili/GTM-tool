import { formatDateTime } from "@/shared/lib/format";

const OFFSET = /(Z|[+-]\d{2}:?\d{2})$/;

/** A stored time shown in the VIEWER's own time zone, with the zone's short name ("IST") after it. The server stores UTC without an offset, so a time with none is read as UTC. The full zone name is in the tooltip. */
export function When({ value }: { value: string }) {
  const stored = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(value);
  const date = new Date(stored && !OFFSET.test(value) ? `${value}Z` : value);
  let zone = "";
  try { zone = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch { /* no Intl zone: leave the tooltip plain */ }
  const text = Number.isNaN(date.getTime()) ? formatDateTime(value) : date.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
  return <span title={zone ? `Shown in your time zone: ${zone}` : "Shown in your time zone"}>{text}</span>;
}

import { formatDateTime, formatStoredTime } from "@/shared/lib/format";

/** A stored time shown in the VIEWER's own time zone (the server stores UTC without an offset), with the zone's name in a tooltip. */
export function When({ value }: { value: string }) {
  let zone = "";
  try { zone = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch { /* no Intl zone: leave the tooltip plain */ }
  return <span title={zone ? `Shown in your time zone: ${zone}` : "Shown in your time zone"}>{formatStoredTime(value) ?? formatDateTime(value)}</span>;
}

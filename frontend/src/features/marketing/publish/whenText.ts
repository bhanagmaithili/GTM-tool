import { stamp } from "../review/utcTime";
import { formatDateTime } from "@/shared/lib/format";

/** A publish or posted time as a clock time in the viewer's zone with the zone named ("23 Nov, 4:30 pm IST"), never a bare browser-zone time; a plain day (no time) stays a date. */
export function whenText(value: string): string {
  return value.includes("T") ? stamp(value) : formatDateTime(value);
}

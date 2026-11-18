/** The server stores times in UTC and sends them with no offset ("2026-11-18T05:00:00"), which a browser reads as ITS OWN
 * zone, so every time on Review & send came out hours off. Add the missing "Z" before the shared formatters read it. A
 * plain day, or a time that already says its offset, passes through unchanged. */
const NO_OFFSET = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/;

export function utc<T extends string | null | undefined>(value: T): T | string {
  return typeof value === "string" && NO_OFFSET.test(value) ? `${value}Z` : value;
}

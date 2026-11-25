/** Shared formatting. Feature code formats dates, numbers and money only through these. */

const EMPTY = "—";

export function formatDate(value: string | Date | null | undefined): string {
  if (!value) return EMPTY;
  const date = typeof value === "string" ? new Date(value) : value;
  if (Number.isNaN(date.getTime())) return EMPTY;
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** A date with no time ("2027-02-12"), as that calendar day wherever the reader is. */
export function formatDay(value: string | null | undefined): string {
  const match = value ? /^(\d{4})-(\d{2})-(\d{2})$/.exec(value) : null;
  if (!match) return formatDate(value);
  return formatDate(new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
}

/** "12 Nov", or "12 Nov 2025" when it isn't this year: a stored time (the server's UTC, with no offset) or a day, as the reader's own day. */
export function formatShortDay(value: string | null | undefined): string {
  if (!value) return EMPTY;
  const plain = /^\d{4}-\d{2}-\d{2}$/.test(value);
  const date = plain ? new Date(Number(value.slice(0, 4)), Number(value.slice(5, 7)) - 1, Number(value.slice(8, 10))) : new Date(/(Z|[+-]\d{2}:?\d{2})$/.test(value) ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return EMPTY;
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(date.getFullYear() === new Date().getFullYear() ? {} : { year: "numeric" }) }); // day first, as the team writes it
}

const STORED_TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$/;

/** A date or time as a change log stored it: a day ("2027-02-12") as that day, a time in the reader's zone. The server
 * stores times in UTC without saying so, so one with no offset is read as UTC. Anything else isn't one: null. */
export function formatStoredTime(value: string): string | null {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return formatDay(value);
  const match = STORED_TIME.exec(value);
  return match ? formatDateTime(match[1] ? value : `${value}Z`) : null;
}

export function formatDateTime(value: string | Date | null | undefined): string {
  if (!value) return EMPTY;
  const date = typeof value === "string" ? new Date(value) : value;
  if (Number.isNaN(date.getTime())) return EMPTY;
  return date.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

const RELATIVE_STEPS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["year", 365 * 24 * 3600],
  ["month", 30 * 24 * 3600],
  ["week", 7 * 24 * 3600],
  ["day", 24 * 3600],
  ["hour", 3600],
  ["minute", 60],
];

export function formatRelative(value: string | Date | null | undefined, now: Date = new Date()): string {
  if (!value) return EMPTY;
  const date = typeof value === "string" ? new Date(value) : value;
  if (Number.isNaN(date.getTime())) return EMPTY;
  const seconds = Math.round((date.getTime() - now.getTime()) / 1000);
  const format = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  for (const [unit, size] of RELATIVE_STEPS) {
    if (Math.abs(seconds) >= size) return format.format(Math.round(seconds / size), unit);
  }
  return "just now";
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined) return EMPTY;
  return new Intl.NumberFormat().format(value);
}

export function formatMoney(value: number | string | null | undefined, currency = "USD"): string {
  if (value === null || value === undefined || value === "") return EMPTY;
  const amount = typeof value === "string" ? Number(value) : value;
  if (Number.isNaN(amount)) return EMPTY;
  return new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(amount);
}

/** "not_interested" → "Not interested". For enum values the API hasn't labelled. */
export function humanize(value: string | null | undefined): string {
  if (!value) return EMPTY;
  const words = value.replace(/[_-]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** "Jordan Blake" → "JB". */
export function initials(name: string | null | undefined): string {
  const parts = (name ?? "").trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  return (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}

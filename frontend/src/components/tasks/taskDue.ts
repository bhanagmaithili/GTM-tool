/**
 * Task due dates are stored as UTC instants. The pickers give wall-clock
 * values with no zone, and passing those straight to the API (or through
 * `new Date("YYYY-MM-DD")`, which is UTC midnight) shifted due times by the
 * UTC offset: a task due "today" showed as overdue all day in US time zones.
 */

const DATE_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/;

/** datetime-local value ("2026-10-25T14:00", wall clock) → ISO instant. */
export function localDateTimeToIso(value: string): string | undefined {
  if (!value) return undefined;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString();
}

/** date value ("2026-10-25") → the end of that local day as an ISO instant. */
export function localDateToEndOfDayIso(value: string): string | undefined {
  const match = DATE_ONLY.exec(value);
  if (!match) return undefined;
  return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]), 23, 59, 0, 0).toISOString();
}

// Older date-only tasks were saved as exactly 00:00 UTC. Treat that instant as
// "this calendar date" rather than as a time, so they don't show a day early
// west of UTC.
function isLegacyDateOnly(date: Date): boolean {
  return date.getUTCHours() === 0 && date.getUTCMinutes() === 0 && date.getUTCSeconds() === 0 && date.getUTCMilliseconds() === 0;
}

/** The local calendar day a task is due on (midnight local), or null. */
export function dueLocalDay(iso?: string | null): Date | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  if (isLegacyDateOnly(date)) return new Date(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate());
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

/** True when the stored value carries no meaningful time of day. */
export function isDateOnlyDue(iso?: string | null): boolean {
  if (!iso) return false;
  const date = new Date(iso);
  return !Number.isNaN(date.getTime()) && isLegacyDateOnly(date);
}

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

/** "YYYY-MM-DD" of the local day a task is due, for <input type="date">. */
export function toLocalDateInput(iso?: string | null): string {
  const day = dueLocalDay(iso);
  return day ? `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}` : "";
}

/**
 * Move a task to another local date. A task with a time keeps its local time
 * of day (a 2 PM task stays 2 PM); one without a time is due end of day.
 */
export function rescheduleToLocalDate(newDate: string, previousIso?: string | null): string | undefined {
  const match = DATE_ONLY.exec(newDate);
  if (!match) return undefined;
  const previous = previousIso ? new Date(previousIso) : null;
  if (!previous || Number.isNaN(previous.getTime()) || isLegacyDateOnly(previous)) return localDateToEndOfDayIso(newDate);
  return new Date(
    Number(match[1]),
    Number(match[2]) - 1,
    Number(match[3]),
    previous.getHours(),
    previous.getMinutes(),
    previous.getSeconds(),
    0,
  ).toISOString();
}

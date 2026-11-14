function clock(date: Date): string {
  return date.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", hour12: true }).toLowerCase();
}

/** A time on the rep's own clock, with the day once it isn't today. */
export function clockTime(value: string, now: Date = new Date()): string {
  const date = new Date(value);
  const today = date.toDateString() === now.toDateString();
  return `${clock(date)}${today ? "" : ` ${date.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}`}`;
}

/** When an approved email goes, on the rep's own clock: "Goes out at 9:05 am (your time)", with the day once it isn't today. */
export function goesOut(value: string, now: Date = new Date()): string {
  return `Goes out at ${clockTime(value, now)} (your time)`;
}

/** When the rep should send it on LinkedIn, always with its day (4 Nov 2026: a bare "12:19 pm" read as today when it meant tomorrow). */
export function plannedWhen(value: string, now: Date = new Date()): string {
  const date = new Date(value);
  if (date.getTime() <= now.getTime()) return "Send it on LinkedIn now, then press Mark sent";
  const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  const day = date.toDateString() === now.toDateString() ? "today" : date.toDateString() === tomorrow.toDateString() ? "tomorrow" : date.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  return `Send it on LinkedIn ${day}, about ${clock(date)} (your time)`;
}

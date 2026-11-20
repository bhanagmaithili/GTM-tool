/** The Sunday that ended the last complete week: a number for a period that ended before it is stale. Weekly numbers arrive after the week ends, so last week's is current until the next sync. */
export function lastCompleteWeekEnd(today: Date = new Date()): Date {
  const monday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ((today.getDay() + 6) % 7));
  return new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() - 1);
}

/** True when a date (an ISO day or timestamp) is for a period that ended before the last complete week. */
export function isStale(asOf: string | null | undefined, today: Date = new Date()): boolean {
  if (!asOf) return false;
  const d = new Date(asOf.length === 10 ? `${asOf}T12:00:00` : asOf);
  return !Number.isNaN(d.getTime()) && d < new Date(lastCompleteWeekEnd(today).getTime() - 12 * 3600 * 1000);
}

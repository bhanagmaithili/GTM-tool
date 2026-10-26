// The Sales Analytics custom date range is only applied once both ends are
// real dates in order. Applying each picker as it changed sent "from → now"
// after the first pick (while the 1W preset still looked active), dropped the
// half-range from the URL, and accepted inverted ranges.
export type CustomRange = { from: string; to: string };

const DATE_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/;

function isRealDate(value: string): boolean {
  const match = DATE_ONLY.exec(value);
  if (!match) return false;
  const [year, month, day] = [Number(match[1]), Number(match[2]), Number(match[3])];
  const date = new Date(year, month - 1, day);
  return date.getFullYear() === year && date.getMonth() === month - 1 && date.getDate() === day;
}

/**
 * `range` is set only for a complete, valid, ordered pair. `error` explains a
 * complete pair that can't be applied; a half-filled pair has neither.
 */
export function resolveCustomRange(from: string, to: string): { range: CustomRange | null; error: string } {
  if (!from || !to) return { range: null, error: "" };
  if (!isRealDate(from) || !isRealDate(to)) return { range: null, error: "Enter both dates as real calendar dates." };
  // YYYY-MM-DD strings sort chronologically.
  if (from > to) return { range: null, error: "The start date is after the end date." };
  return { range: { from, to }, error: "" };
}

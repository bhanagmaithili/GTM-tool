const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const day = { format: (date: Date) => `${date.getDate()} ${MONTHS[date.getMonth()]}` };
const parse = (iso: string) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return new Date(Number.NaN);
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y ?? 0, (m ?? 1) - 1, d ?? 1);
};

/** The dates a Quota card counts, from the card's own first and last day: up to today while the month or quarter is running, to its last day once it is over. "1 Nov – 21 Nov", "1 Oct – 31 Oct". */
export function quotaWindow(windowStart: string, windowEnd: string, today: Date = new Date()): string {
  const first = parse(windowStart);
  const last = parse(windowEnd);
  if (Number.isNaN(first.getTime()) || Number.isNaN(last.getTime())) return "";
  const end = today < first ? first : today > last ? last : today;
  return `${day.format(first)} – ${day.format(end)}`;
}

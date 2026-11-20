const MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });

/** The dates a Quota card counts: the month from its first day to today (or its last day, once it is over); a quarter by its name. "November 2026" -> "1 Nov – 21 Nov". */
export function quotaWindow(period: "month" | "quarter", monthLabel: string, quarterLabel: string, today: Date = new Date()): string {
  if (period === "quarter") return `${quarterLabel}, to date`;
  const [name, year] = monthLabel.toLowerCase().split(/\s+/);
  const month = MONTHS.indexOf(name ?? "");
  const y = Number(year);
  if (month < 0 || !Number.isFinite(y)) return monthLabel;
  const first = new Date(y, month, 1);
  const last = new Date(y, month + 1, 0);
  const end = today < first ? first : today > last ? last : today;
  return `${day.format(first)} – ${day.format(end)}`;
}

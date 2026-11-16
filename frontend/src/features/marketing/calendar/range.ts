/** Date windows for the content calendar. Plain YYYY-MM-DD strings, so no time zone can move a brief to another day. */
export type CalendarView = "month" | "week";

const pad = (n: number) => String(n).padStart(2, "0");
export const isoDay = (d: Date): string => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const parseDay = (iso: string): Date => new Date(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10)));
export const addDays = (iso: string, days: number): string => {
  const d = parseDay(iso);
  d.setDate(d.getDate() + days);
  return isoDay(d);
};

/** The window shown for an anchor day: the whole calendar month, or the Monday-to-Sunday week it falls in. */
export function windowFor(view: CalendarView, anchor: string): { start: string; end: string } {
  const d = parseDay(anchor);
  if (view === "month") return { start: isoDay(new Date(d.getFullYear(), d.getMonth(), 1)), end: isoDay(new Date(d.getFullYear(), d.getMonth() + 1, 0)) };
  const monday = addDays(anchor, -((d.getDay() + 6) % 7));
  return { start: monday, end: addDays(monday, 6) };
}

/** The anchor one step earlier (-1) or later (1) in the chosen view. */
export function step(view: CalendarView, anchor: string, direction: 1 | -1): string {
  if (view === "week") return addDays(anchor, 7 * direction);
  const d = parseDay(anchor);
  return isoDay(new Date(d.getFullYear(), d.getMonth() + direction, 1));
}

export function titleFor(view: CalendarView, anchor: string): string {
  const { start, end } = windowFor(view, anchor);
  const fmt = (iso: string, opts: Intl.DateTimeFormatOptions) => parseDay(iso).toLocaleDateString("en-GB", opts);
  return view === "month" ? fmt(start, { month: "long", year: "numeric" }) : `${fmt(start, { day: "numeric", month: "short" })} – ${fmt(end, { day: "numeric", month: "short", year: "numeric" })}`;
}

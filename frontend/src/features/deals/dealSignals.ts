import type { PicklistOption } from "@/shared/api/generated/model";
import { hasFlag } from "@/shared/lib/picklists";

/** The real close date shows from Qualified Lead on (per the workspace's stage rules). */
export function showsCloseDate(stageRules: PicklistOption[] | undefined, stage: string): boolean {
  return hasFlag(stageRules, stage, "shows_close_date");
}

/** The two sources a rep says. The CRM works out every other one when the deal's created. */
const CHOSEN_SOURCES = ["referral", "partner"];

export function chosenSources(sources: PicklistOption[] | undefined): PicklistOption[] {
  return (sources ?? []).filter((option) => CHOSEN_SOURCES.includes(option.value));
}

export function isChosenSource(value: string | null | undefined): boolean {
  return CHOSEN_SOURCES.includes(value ?? "");
}

/** A source that's not on the list (an old import's name, or none at all) isn't a source: it reads as Unknown. */
export function sourceLabel(sources: PicklistOption[] | undefined, value: string | null | undefined): string {
  return sources?.find((option) => option.value === value)?.label ?? "Unknown";
}

/** Stages where a first meeting is booked and ahead: Sales' Discovery and Demo scheduled, and the partner pipeline's Meeting scheduled. */
const FIRST_MEETING_BOOKED = ["discovery_scheduled", "demo_scheduled", "p_first_meeting_scheduled"];

/** The meeting's date has gone by but the deal still says it's ahead: nobody has moved it on or logged what happened. */
export function meetingOverdue(stage: string, date: string | null, now: Date): boolean {
  return FIRST_MEETING_BOOKED.includes(stage) && isPast(date, now);
}

/** A date-only value ("2026-10-27") as a local calendar date, so it never shifts a day. */
export function localDate(value: string): Date {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(year, month - 1, day);
}

export function isPast(value: string | null, now: Date): boolean {
  if (!value) return false;
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return localDate(value) < today;
}

/** "12 Feb", or "12 Feb 2027" outside this year. */
export function shortDate(value: string, now: Date = new Date()): string {
  const date = localDate(value);
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short", ...(date.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }) });
}

import type { PicklistOption } from "@/shared/api/generated/model";
import { hasFlag } from "@/shared/lib/picklists";

/** The real close date shows from Qualified Lead on (per the workspace's stage rules). */
export function showsCloseDate(stageRules: PicklistOption[] | undefined, stage: string): boolean {
  return hasFlag(stageRules, stage, "shows_close_date");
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

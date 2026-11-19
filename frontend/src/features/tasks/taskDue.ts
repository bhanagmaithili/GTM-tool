/*
 * When work is due, as a rep reads it: overdue, today, tomorrow, later this
 * week, later, or no date, on their own clock.
 */

import { workingIn } from "@/shared/session/workspace";

export type DueBucket = "overdue" | "today" | "tomorrow" | "week" | "later" | "none";

export const BUCKETS: { key: DueBucket; label: string }[] = [
  { key: "overdue", label: "Overdue" },
  { key: "today", label: "Today" },
  { key: "tomorrow", label: "Tomorrow" },
  { key: "week", label: "Later this week" },
  { key: "later", label: "Later" },
  { key: "none", label: "No date" },
];

const DAY = 86_400_000;

function startOfDay(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

/** Days from today's midnight to the date's midnight. */
function dayOffset(date: Date, now: Date): number {
  return Math.round((startOfDay(date).getTime() - startOfDay(now).getTime()) / DAY);
}

export function bucketOf(due: string | null | undefined, now: Date): DueBucket {
  if (!due) return "none";
  const at = new Date(due);
  if (at < now) return "overdue";
  const offset = dayOffset(at, now);
  if (offset <= 0) return "today";
  if (offset === 1) return "tomorrow";
  // "This week" runs to the end of Sunday.
  const daysToSunday = (7 - now.getDay()) % 7;
  return offset <= daysToSunday ? "week" : "later";
}

// Always with am/pm: some browser locales drop it ("5:30"), which cannot be told from 5:30 in the morning.
const time = (at: Date) => at.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", hour12: true });

/** "2 days overdue", "Today 4:00 PM", "Tomorrow 9:00 AM", "Thu 9:00 AM", "12 Nov". */
export function dueLabel(due: string | null | undefined, now: Date): string {
  if (!due) return "No date";
  const at = new Date(due);
  const bucket = bucketOf(due, now);
  if (bucket === "overdue") {
    const days = -dayOffset(at, now);
    if (days <= 0) {
      const hours = Math.max(1, Math.round((now.getTime() - at.getTime()) / 3_600_000));
      return `${hours}h overdue`;
    }
    return days === 1 ? "Since yesterday" : `${days} days overdue`;
  }
  if (bucket === "today") return `Today ${time(at)}`;
  if (bucket === "tomorrow") return `Tomorrow ${time(at)}`;
  if (bucket === "week") return `${at.toLocaleDateString(undefined, { weekday: "short" })} ${time(at)}`;
  return at.toLocaleDateString(undefined, { day: "numeric", month: "short", ...(at.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }) });
}

export type Snooze = "hours" | "tomorrow" | "monday" | "week";

export const SNOOZES: { key: Snooze; label: string }[] = [
  { key: "hours", label: "In 3 hours" },
  { key: "tomorrow", label: "Tomorrow morning" },
  { key: "monday", label: "Next Monday" },
  { key: "week", label: "In a week" },
];

/** The new due time for a snooze; mornings land at the rep's chosen hour. */
export function snoozeTo(snooze: Snooze, now: Date, morningHour = 9): Date {
  const morning = (offsetDays: number) => {
    const at = startOfDay(now);
    at.setDate(at.getDate() + offsetDays);
    at.setHours(morningHour, 0, 0, 0);
    return at;
  };
  if (snooze === "hours") {
    const at = new Date(now.getTime() + 3 * 3_600_000);
    at.setMinutes(at.getMinutes() < 30 ? 0 : 30, 0, 0);
    return at;
  }
  if (snooze === "tomorrow") return morning(1);
  if (snooze === "monday") return morning(((8 - now.getDay()) % 7) || 7);
  return morning(7);
}

/** Where a task's record lives in the app. */
export function recordHref(record: { type: string; id: string }): string {
  if (record.type === "sequence") return `/sequences/${record.id}?tab=people&missing=phone`;
  if (record.type === "event") return `/events/${record.id}`;
  if (record.type === "contact") return `/prospects/${record.id}`;
  if (record.type === "deal") return `/deals/${record.id}`;
  // A Partnerships day opens the partner account (R5.1).
  return workingIn() === "partner" ? `/partners/accounts/${record.id}` : `/accounts/${record.id}`;
}

// A campaign's tasks are decided on Review & send, where the choices are.
export const CAMPAIGN_ACTIONS = new Set(["start_campaign", "campaign_finished", "add_signal_touch", "pause_campaign", "continue", "reschedule_after", "create_referral_contact", "mark_meeting_booked", "replace_contact", "reply_opted_out", "scheduled_held"]);

// A reminder about a place in the app, not about a record: where it opens.
const ACTION_HREFS: Record<string, string> = { overdue_followups: "/review-send#review-overdue-section" };
export const actionHref = (action?: string | null): string | undefined => (action ? ACTION_HREFS[action] : undefined);

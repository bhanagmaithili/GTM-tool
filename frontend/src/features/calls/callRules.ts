import type { PicklistOption } from "@/shared/api/generated/model";
import { hasFlag } from "@/shared/lib/picklists";

export type DispositionGroup = "positive" | "follow_up" | "negative" | "no_contact";

export const GROUP_LABELS: Record<DispositionGroup, string> = {
  positive: "Positive",
  follow_up: "Follow-up",
  negative: "Negative",
  no_contact: "No contact",
};

const GROUP_ORDER: DispositionGroup[] = ["positive", "follow_up", "negative", "no_contact"];

/** Keys that pick a disposition in one press, in the order the picker lists them. */
export const SHORTCUT_KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "q", "w", "e", "r", "t", "y"];

export function groupOf(option: PicklistOption): DispositionGroup {
  const flags = option.flags ?? {};
  if (flags.positive) return "positive";
  if (flags.negative) return "negative";
  if (flags.no_contact) return "no_contact";
  return "follow_up";
}

/** The workspace's dispositions in picker groups, each with its one-key shortcut. */
export function groupDispositions(options: PicklistOption[]) {
  const ordered = GROUP_ORDER.flatMap((group) => options.filter((option) => groupOf(option) === group));
  const shortcuts = new Map(ordered.map((option, index) => [option.value, SHORTCUT_KEYS[index]]));
  return GROUP_ORDER.map((group) => ({
    group,
    label: GROUP_LABELS[group],
    options: ordered.filter((option) => groupOf(option) === group).map((option) => ({ option, key: shortcuts.get(option.value) })),
  })).filter((section) => section.options.length > 0);
}

/** What the disposition says happened on the line: spoke, asked for a callback, or nobody answered. */
export function suggestedOutcome(dispositions: PicklistOption[] | undefined, disposition: string): string | null {
  if (hasFlag(dispositions, disposition, "callback")) return "callback";
  if (hasFlag(dispositions, disposition, "spoke")) return "connected";
  if (hasFlag(dispositions, disposition, "no_contact")) return "attempted";
  return null;
}

export function needsFollowUp(dispositions: PicklistOption[] | undefined, disposition: string): boolean {
  return hasFlag(dispositions, disposition, "follow_up");
}

const STATUS_FLAG = "status_";
const HARD_NO = new Set(["not_interested", "dnd"]);
/** A wrong number is about the phone, not the person: it marks the phone invalid and never changes their status. */
export const WRONG_NUMBER = "invalid_number_wrong_number";

/**
 * The prospect status a disposition moves to, or undefined to leave it.
 * A booked meeting is never downgraded, and Not interested or DND only move
 * to a booked meeting (the classic rule). A wrong number never moves it.
 */
export function statusAfterCall(dispositions: PicklistOption[] | undefined, disposition: string, current: string | null): string | undefined {
  if (disposition === WRONG_NUMBER) return undefined;
  const option = dispositions?.find((item) => item.value === disposition);
  const flags = option?.flags ?? {};
  const flag = Object.keys(flags).find((name) => name.startsWith(STATUS_FLAG) && flags[name]);
  const target = flag?.slice(STATUS_FLAG.length);
  if (!target || target === current) return undefined;
  if (current === "meeting_booked") return undefined;
  if (current && HARD_NO.has(current) && target !== "meeting_booked") return undefined;
  return target;
}

/** Tomorrow at the rep's chosen hour, as a value for a datetime-local input. */
export function defaultFollowUp(hour: number, now: Date = new Date()): string {
  const target = new Date(now);
  target.setDate(target.getDate() + 1);
  target.setHours(hour, 0, 0, 0);
  return toLocalInput(target);
}

export function toLocalInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** A datetime-local value as an ISO instant, or null when it isn't a real date. */
export function fromLocalInput(value: string): string | null {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

/** "Demo Scheduled/Booked call with Ana Ruiz: notes", the classic timeline wording. */
export function callSummary(dispositionLabel: string, who: string, notes: string): string {
  const head = `${dispositionLabel} call with ${who}`;
  return notes.trim() ? `${head}: ${notes.trim()}` : head;
}

/** The email lane's rule for the sequence status after a manual email log (classic PRO-108). */
export function sequenceStatusAfterEmail(outcome: string, current: string | null): string | undefined {
  if (outcome === "meeting_booked") return current === "meeting_booked" ? undefined : "meeting_booked";
  if (current === "meeting_booked" || current === "not_interested") return undefined;
  if (outcome === "replied") return current === "replied" ? undefined : "replied";
  if (!current || current === "ready" || current === "research_needed") return "sent";
  return undefined;
}

import type { DealOptions } from "@/shared/api/generated/model";
import { hasFlag } from "@/shared/lib/picklists";

// The server requires a reason for these whatever a workspace's stage rules say, so the dialog always asks.
const REASON_REQUIRED = new Set(["closed_lost", "not_a_fit", "cold"]);
const REASON_OPTIONAL = new Set(["on_hold"]);
const DO_NOT_TARGET = new Set(["closed_lost", "not_a_fit", "cold", "on_hold"]);
const REVISIT = new Set(["on_hold", "nurture"]);

export interface StageAsks {
  needsReason: boolean;
  asksReason: boolean;
  asksDoNotTarget: boolean;
  asksRevisit: boolean;
  needsRevisit: boolean;
}

/** What moving a deal to this stage asks of the person. */
export function stageAsks(options: DealOptions | undefined, stage: string): StageAsks {
  const needsReason = REASON_REQUIRED.has(stage) || hasFlag(options?.stage_rules, stage, "requires_close_reason");
  return {
    needsReason,
    asksReason: needsReason || REASON_OPTIONAL.has(stage) || hasFlag(options?.stage_rules, stage, "asks_close_reason"),
    asksDoNotTarget: DO_NOT_TARGET.has(stage),
    asksRevisit: REVISIT.has(stage),
    needsRevisit: stage === "on_hold",
  };
}

export interface CloseDraft {
  reason: string;
  detail: string;
  doNotTarget: boolean;
  doNotTargetReason: string;
  revisit: string;
}

/** A date with no time, in the reader's own calendar. */
function isoDay(day: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
}

export function monthsFromNow(months: number, today: Date = new Date()): string {
  const target = new Date(today.getFullYear(), today.getMonth() + months, today.getDate());
  // Past a short month's end (30 November + 3 months), land on the last day rather than rolling into the next month.
  if (target.getDate() !== today.getDate()) target.setDate(0);
  return isoDay(target);
}

/** On hold starts three months out; nurture only has a date if someone gives it one. */
export function freshClose(stage: string, today: Date = new Date()): CloseDraft {
  return { reason: "", detail: "", doNotTarget: false, doNotTargetReason: "", revisit: stage === "on_hold" ? monthsFromNow(3, today) : "" };
}

/** What's still missing before the move can go, or null. */
export function closeProblem(asks: StageAsks, draft: CloseDraft, today: Date = new Date()): string | null {
  if (asks.needsReason && !draft.reason) return "Pick a reason";
  if (asks.asksDoNotTarget && draft.doNotTarget && !draft.doNotTargetReason.trim()) return "Say why this account shouldn't be targeted";
  if (asks.needsRevisit && !draft.revisit) return "Pick a revisit date";
  if (asks.asksRevisit && draft.revisit && draft.revisit <= isoDay(today)) return "The revisit date has to be in the future";
  return null;
}

/** The fields the move request takes, left out when they don't apply. */
export function closeFields(asks: StageAsks, draft: CloseDraft) {
  return {
    reason: asks.asksReason ? draft.reason || null : null,
    reasonDetail: asks.asksReason ? draft.detail.trim() || null : null,
    doNotTarget: asks.asksDoNotTarget && draft.doNotTarget,
    doNotTargetReason: asks.asksDoNotTarget && draft.doNotTarget ? draft.doNotTargetReason.trim() : null,
    revisitDate: asks.asksRevisit ? draft.revisit || null : null,
  };
}

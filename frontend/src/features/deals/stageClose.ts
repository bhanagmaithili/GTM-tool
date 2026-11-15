import type { DealOptions } from "@/shared/api/generated/model";
import { hasFlag } from "@/shared/lib/picklists";

// The server requires a reason for these whatever a workspace's stage rules say, so the dialog always asks.
const REASON_REQUIRED = new Set(["closed_lost", "not_a_fit", "cold"]);
const REASON_OPTIONAL = new Set(["on_hold"]);
const DO_NOT_TARGET = new Set(["closed_lost", "not_a_fit", "cold", "on_hold"]);
// Sales' Closed won, and the partner pipeline's Signed.
const WON_STAGES = new Set(["closed_won", "p_signed"]);
const REVISIT = new Set(["on_hold", "nurture"]);

export const MIN_NOTE_CHARS = 30;
export const DEAL_WON = "deal_won";
export const LOST_TO_COMPETITOR = "lost_to_competitor";
export const COMPETITORS = ["Rocketlane", "GuideCX", "Kantata", "Certinia"];

export type KeepWatching = "yes" | "no" | "until";

export interface StageAsks {
  /** A rep moving a deal here has to say what happened and whether to keep watching it. */
  needsNote: boolean;
  /** A win is a reason of its own, in the one reason list. */
  offersDealWon: boolean;
  needsReason: boolean;
  asksReason: boolean;
  asksDoNotTarget: boolean;
  asksRevisit: boolean;
  needsRevisit: boolean;
}

/** What moving a deal to this stage asks of the person. */
export function stageAsks(options: DealOptions | undefined, stage: string): StageAsks {
  const needsNote = hasFlag(options?.stage_rules, stage, "needs_note");
  const needsReason = needsNote || REASON_REQUIRED.has(stage) || hasFlag(options?.stage_rules, stage, "requires_close_reason");
  return {
    needsNote,
    offersDealWon: needsNote && WON_STAGES.has(stage),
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
  note: string;
  competitor: string;
  keepWatching: KeepWatching | "";
  watchUntil: string;
  reengage: string;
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
export function freshClose(stage: string, today: Date = new Date(), asks?: StageAsks): CloseDraft {
  return {
    reason: asks?.offersDealWon ? DEAL_WON : "", detail: "", doNotTarget: false, doNotTargetReason: "", revisit: stage === "on_hold" ? monthsFromNow(3, today) : "",
    note: "", competitor: "", keepWatching: "", watchUntil: "", reengage: "",
  }; // prettier-ignore
}

/** What's still missing before the move can go, or null. */
export function closeProblem(asks: StageAsks, draft: CloseDraft, today: Date = new Date(), hasRecording = false): string | null {
  if (asks.needsNote && !hasRecording && draft.note.trim().length < MIN_NOTE_CHARS) return `Say what happened, in at least ${MIN_NOTE_CHARS} characters, or record it`;
  if (asks.needsReason && !draft.reason) return "Pick a reason";
  if (asks.needsNote && draft.reason === LOST_TO_COMPETITOR && !draft.competitor.trim()) return "Say which competitor";
  if (asks.needsNote && !draft.doNotTarget && !draft.keepWatching) return "Say whether to keep watching it";
  if (asks.needsNote && !draft.doNotTarget && draft.keepWatching === "until" && !(draft.watchUntil > isoDay(today))) return "Pick a day in the future to stop watching";
  if (asks.asksDoNotTarget && draft.doNotTarget && !draft.doNotTargetReason.trim()) return "Say why this account shouldn't be targeted";
  if (asks.needsRevisit && !draft.revisit) return "Pick a revisit date";
  if (asks.asksRevisit && draft.revisit && draft.revisit <= isoDay(today)) return "The revisit date has to be in the future";
  return null;
}

export interface StageNoteBody {
  note: string | null;
  audio_id?: string;
  reason_category: string;
  competitor: string | null;
  keep_watching: KeepWatching;
  watch_until: string | null;
  reengage_trigger: string | null;
}

/** The note itself. Marking a deal do not target already means it's never watched, so that isn't asked. */
function stageNoteOf(draft: CloseDraft): StageNoteBody {
  const keep = draft.doNotTarget ? "no" : draft.keepWatching || "yes";
  return {
    note: draft.note.trim() || null, reason_category: draft.reason, competitor: draft.reason === LOST_TO_COMPETITOR ? draft.competitor.trim() : null, keep_watching: keep,
    watch_until: keep === "until" ? draft.watchUntil : null, reengage_trigger: draft.reengage.trim() || null,
  }; // prettier-ignore
}

/** The fields the move request takes, left out when they don't apply. With a note, the note carries the reason and the words. */
export function closeFields(asks: StageAsks, draft: CloseDraft) {
  return {
    reason: asks.asksReason && !asks.needsNote ? draft.reason || null : null,
    reasonDetail: asks.asksReason && !asks.needsNote ? draft.detail.trim() || null : null,
    stageNote: asks.needsNote ? stageNoteOf(draft) : null,
    doNotTarget: asks.asksDoNotTarget && draft.doNotTarget,
    doNotTargetReason: asks.asksDoNotTarget && draft.doNotTarget ? draft.doNotTargetReason.trim() : null,
    revisitDate: asks.asksRevisit ? draft.revisit || null : null,
  };
}

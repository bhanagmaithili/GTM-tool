import type { DealAttention, FirstMeeting, MyDeal, MyDecision } from "@/shared/api/generated/model";
import type { TagColor } from "@/shared/ui";
import { formatDate } from "@/shared/lib/format";
import type { DealRow, QualifyRow } from "./types";

const MOVES = new Set(["waiting_on_us", "next_step_overdue", "no_next_step"]);

/** A deal once, with My day's reasons and the deal cycle's tag together. Deals with a clear move stand alone; the merely quiet can group. */
export function dealRows(attention: DealAttention[], cycle: MyDeal[]): { moves: DealRow[]; quiet: DealRow[] } {
  const rows = new Map<string, DealRow>();
  for (const deal of attention) {
    rows.set(deal.id, {
      id: deal.id,
      name: deal.name,
      value: deal.value ?? null,
      stage: deal.stage,
      daysInStage: deal.days_in_stage,
      reasons: deal.reasons,
      nextStep: deal.next_step ?? null,
      nextStepDueAt: deal.next_step_due_at ?? null,
      engagement: null,
      nextAction: null,
    });
  }
  for (const deal of cycle) {
    const row = rows.get(deal.deal_id);
    if (row) {
      row.engagement = deal.engagement ?? null;
      row.nextAction = deal.next_action ?? null;
    } else {
      rows.set(deal.deal_id, {
        id: deal.deal_id,
        name: deal.deal_name,
        value: null,
        stage: null,
        daysInStage: null,
        reasons: [],
        nextStep: null,
        nextStepDueAt: null,
        engagement: deal.engagement ?? null,
        nextAction: deal.next_action ?? null,
      });
    }
  }
  const all = [...rows.values()];
  const isMove = (row: DealRow) => row.reasons.some((reason) => MOVES.has(reason)) || row.engagement?.state === "waiting_on_us";
  return { moves: all.filter(isMove), quiet: all.filter((row) => !isMove(row)) };
}

/** One question per deal, however many places ask it. */
export function qualifyRows(decisions: MyDecision[], firstMeetings: FirstMeeting[], now: Date): QualifyRow[] {
  const rows = new Map<string, QualifyRow>();
  for (const decision of decisions) {
    rows.set(decision.deal_id, { dealId: decision.deal_id, dealName: decision.deal_name, dueAt: decision.due_at ?? null, overdue: decision.overdue, decision: true, firstMeeting: null });
  }
  for (const first of firstMeetings) {
    const key = first.deal?.id ?? `meeting:${first.meeting_id}`;
    const row = rows.get(key);
    const overdue = new Date(first.due) < now;
    if (row) {
      row.firstMeeting = first;
      row.overdue = row.overdue || overdue;
      row.dueAt = row.dueAt ?? first.due;
    } else {
      rows.set(key, { dealId: first.deal?.id ?? null, dealName: first.deal?.name ?? first.account.name, dueAt: first.due, overdue, decision: false, firstMeeting: first });
    }
  }
  return [...rows.values()];
}

export interface DealReason {
  tag?: { label: string; color: TagColor };
  text?: string;
  others: string[];
}

const QUIET = new Set(["gone_quiet", "chasing", "cooling", "not_started"]);

/** The one plain reason a deal is on the list, the first of these that holds. The rest go in the tooltip. */
export function dealReason(row: DealRow): DealReason {
  const reasons: DealReason[] = [];
  const state = row.engagement?.state;
  const label = row.engagement?.label;
  if (state === "waiting_on_us" || row.reasons.includes("waiting_on_us")) reasons.push({ tag: { label: label ?? "Waiting on us", color: "amber" }, others: [] });
  if (row.reasons.includes("next_step_overdue")) reasons.push({ text: row.nextStepDueAt ? `Next step was due ${formatDate(row.nextStepDueAt)}` : "Next step is overdue", others: [] });
  if (row.reasons.includes("no_next_step")) reasons.push({ text: "No next step", others: [] });
  if (state && QUIET.has(state) && label) reasons.push({ tag: { label, color: "gray" }, others: [] });
  if (row.reasons.includes("stalled")) reasons.push({ text: `Over stage limit · ${row.daysInStage ?? 0}d in stage`, others: [] });
  if (row.reasons.includes("no_touch")) reasons.push({ text: "Quiet for 14+ days", others: [] });
  if (row.reasons.includes("no_contact")) reasons.push({ text: "No contact on the deal", others: [] });
  const [first, ...rest] = reasons;
  if (!first) return { others: [] };
  return { ...first, others: rest.map((reason) => reason.tag?.label ?? reason.text ?? "") };
}

const countWeekdays = (from: Date, to: Date) => {
  let days = 0;
  const at = new Date(from.getFullYear(), from.getMonth(), from.getDate());
  const end = new Date(to.getFullYear(), to.getMonth(), to.getDate());
  while (at < end) {
    at.setDate(at.getDate() + 1);
    if (at.getDay() !== 0 && at.getDay() !== 6) days += 1;
  }
  return days;
};

// The decision is due on business day 5 of the clock, so the ladder's day 7 and day 10 fall 2 and 5 business days after it.
const DAYS_TO_DECIDE = 5;

/** Whether the reminder ladder has reached the Head of Sales or the CEO, from the due date and nothing else. */
export function ladderNote(dueAt: Date, now: Date): string {
  const day = DAYS_TO_DECIDE + countWeekdays(dueAt, now);
  if (day >= 10) return "overdue · CEO asked";
  if (day >= 7) return "overdue · Head of Sales asked";
  return "overdue";
}

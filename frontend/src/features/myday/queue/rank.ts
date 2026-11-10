import type { Bucket, QueueItem, QueueKind } from "./types";

const BY_KIND: Record<QueueKind, Bucket> = {
  needs_you: 1,
  fit_account: 1,
  no_campaign: 4,
  missing_notes: 1,
  reply: 2,
  deal_drafts: 2,
  pricing: 2,
  escalation: 2,
  update_asked: 2,
  research: 2,
  callback: 3,
  step: 3,
  commitment: 3,
  task: 3,
  qualify: 3,
  suggestion: 3,
  intent: 3,
  log_outcome: 3,
  link_account: 3,
  new_lead: 3,
  meddpicc: 3,
  move_ask: 3,
  campaign_steps: 4,
  backlog: 4,
  agency: 4,
  partner_research: 4,
  older: 4,
  pauses_review: 4,
  prospects_review: 4,
  to_fix: 5,
  deal_move: 5,
  cooling: 5,
  close_date: 5,
  inbox: 5,
};

/** What moves a row up from where its kind sits: someone's waiting, it's late, or the meeting has only just ended. */
export interface RankFacts {
  overdue?: boolean;
  /** A meeting that ended under 24 hours ago. */
  fresh?: boolean;
  waitingOnUs?: boolean;
  /** A deal-risk or champion-moved alert. */
  atRisk?: boolean;
  /** The migration's follow-ups: all due the day it ran, so by date they'd sit above what's really due. */
  backlog?: boolean;
}

export function bucketFor(kind: QueueKind, facts: RankFacts = {}): Bucket {
  if (facts.backlog) return 4;
  if (kind === "log_outcome" && facts.fresh) return 1;
  if (kind === "deal_move" && facts.waitingOnUs) return 2;
  if ((kind === "callback" || kind === "qualify" || kind === "new_lead") && facts.overdue) return 2;
  if (kind === "intent" && facts.atRisk) return 2;
  return BY_KIND[kind];
}

/** By bucket, then what's due soonest (no date last), then the bigger deal. */
export function compareItems(a: QueueItem, b: QueueItem): number {
  if (a.bucket !== b.bucket) return a.bucket - b.bucket;
  const dueA = a.dueAt?.getTime() ?? Infinity;
  const dueB = b.dueAt?.getTime() ?? Infinity;
  if (dueA !== dueB) return dueA - dueB;
  return (b.value ?? 0) - (a.value ?? 0);
}

export function rank(items: QueueItem[]): QueueItem[] {
  return [...items].sort(compareItems);
}

import { DUE_KINDS } from "./buildQueue";
import type { QueueItem, QueueKind } from "./types";

/** What the header's counts filter the queue to: each one exactly what its number counts. */
export type DayFilter = "overdue" | "today" | "approve";

// The header's "to approve" is the campaign steps plus the deal drafts waiting on Review & send.
const APPROVE_KINDS = new Set<QueueKind>(["campaign_steps", "deal_drafts"]);

export const FILTER_LABEL: Record<DayFilter, string> = { overdue: "overdue", today: "due today", approve: "to approve" };

/** The day's counts: tasks, steps and follow-ups due before now (overdue), or later today (today). */
export function matches(filter: DayFilter, item: QueueItem, now: Date): boolean {
  if (filter === "approve") return APPROVE_KINDS.has(item.kind);
  if (!DUE_KINDS.has(item.kind) || !item.dueAt) return false;
  const tonight = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 23, 59, 59, 999);
  return filter === "overdue" ? item.dueAt < now : item.dueAt >= now && item.dueAt <= tonight;
}

import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";

// Already gone, waiting on someone else, or not the rep's to act on any more.
const HANDLED = new Set(["approved", "scheduled", "sent", "skipped", "checking"]);

/** The cards a rep works through, in the order the page shows them (spec 53.5): Needs you, Replies, Due today, Overdue. */
export function workOrder(data: Pick<ReviewPage, "needs_you" | "replies" | "due_today" | "overdue"> | undefined): DraftCard[] {
  if (!data) return [];
  const seen = new Set<string>();
  return [...(data.needs_you ?? []), ...data.replies, ...data.due_today, ...data.overdue].filter((card) => !seen.has(card.id) && Boolean(seen.add(card.id)));
}

/** The next card after ``after`` the rep can act on, whatever its type. Cards done here are skipped while the page catches up. */
export function nextAfter(order: DraftCard[], after: string, done: ReadonlySet<string>): DraftCard | null {
  const index = order.findIndex((card) => card.id === after);
  return order.slice(index + 1).find((card) => !done.has(card.id) && !HANDLED.has(card.status)) ?? null;
}

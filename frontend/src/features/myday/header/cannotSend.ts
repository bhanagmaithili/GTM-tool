import type { InboxesOverview } from "@/shared/api/generated/model";

/** None of this person's own outreach inboxes can send today. Admins are given everyone's, so only their own count here. */
export function cannotSend(overview: InboxesOverview | undefined, meId: string | undefined): boolean {
  if (!overview || !meId) return false;
  const mine = overview.inboxes.filter((inbox) => inbox.owner.id === meId);
  return mine.length > 0 && mine.every((inbox) => inbox.cap_today <= 0);
}

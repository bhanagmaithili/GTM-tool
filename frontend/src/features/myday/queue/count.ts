import type { QueueEntry } from "./group";
import type { QueueItem } from "./types";

/** How many things a row stands for. Most rows are one thing; a few say "6 drafts to approve" or "14 accounts to assign", and that is 6 or 14. */
export function itemsIn(item: QueueItem): number {
  switch (item.kind) {
    case "deal_drafts":
    case "campaign_steps":
    case "partner_research":
    case "agency":
    case "older":
    case "pauses_review":
    case "prospects_review":
      return Math.max(item.source.count, 0);
    case "research":
      return Math.max(item.source.total, 0);
    case "backlog":
      return Math.max(item.source.unassigned, 0);
    case "to_fix":
      return Math.max(item.source.count ?? 1, 1);
    case "no_campaign":
      return Math.max(item.source.none_yet + item.source.not_enrolled, 1);
    default:
      return 1;
  }
}

/** A group of four or more of the same thing is that many things, not one. */
export const itemsInEntry = (entry: QueueEntry): number => (entry.type === "item" ? itemsIn(entry.item) : entry.items.reduce((sum, item) => sum + itemsIn(item), 0));

/** What each tab of the queue says: things, in all and under each verb. */
export function verbCounts(entries: QueueEntry[]): Record<"all" | QueueItem["verb"], number> {
  const out = { all: 0, approve: 0, decide: 0, do: 0 };
  for (const entry of entries) {
    const things = itemsInEntry(entry);
    out[entry.verb] += things;
    out.all += things;
  }
  return out;
}

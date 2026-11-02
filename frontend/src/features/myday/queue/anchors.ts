import type { QueueEntry } from "./group";

/** Where training points on a row: the first of each kind, and the older names those spots had. */
export function anchors(entry: QueueEntry, seen: Set<string>, intentIndex: { at: number }): { tour?: string; tourInner?: string } {
  const kind = entry.type === "item" ? entry.item.kind : entry.items[0].kind;
  const first = !seen.has(kind);
  seen.add(kind);
  if (kind === "intent") {
    const index = intentIndex.at++;
    return { tour: first ? `myday-row-${kind}` : undefined, tourInner: `intent-alert-${index}` };
  }
  if (!first) return {};
  if (kind === "missing_notes") return { tour: `myday-row-${kind}`, tourInner: "myday-missing-notes" };
  if (kind === "cooling" || (kind === "deal_move" && !seen.has("cooling"))) return { tour: `myday-row-${kind}`, tourInner: "myday-reengage" };
  return { tour: `myday-row-${kind}` };
}

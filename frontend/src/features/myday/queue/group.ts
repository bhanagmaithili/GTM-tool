import type { TaskItem } from "@/shared/api/generated/model";
import type { QueueItem, QueueVerb } from "./types";

export const GROUP_AT = 4;
const STEP_WORDS: Record<string, string> = { call: "call", email: "email", linkedin: "LinkedIn", whatsapp: "WhatsApp", task: "task" };

export type QueueEntry =
  | { type: "item"; id: string; verb: QueueVerb; item: QueueItem }
  | { type: "group"; id: string; verb: QueueVerb; key: string; items: QueueItem[]; title: string };

export const tasksOf = (items: QueueItem[]): TaskItem[] => items.flatMap((item) => (item.kind === "task" || item.kind === "step" || item.kind === "commitment" ? [item.source] : []));

/** Calls are moved together: warm follow-ups, or a campaign's call step for many people. */
export function isCallGroup({ key, items }: Extract<QueueEntry, { type: "group" }>): boolean {
  const first = items[0];
  return key === "warm_followups" || (first.kind === "step" && first.source.step?.type === "call");
}

function groupTitle(key: string, items: QueueItem[]): string {
  const n = items.length;
  if (key === "warm_followups") return `${n} warm follow-ups from past replies`;
  if (key === "close_dates") return `${n} close dates to fix`;
  if (key === "cooling") return `${n} deals cooling or gone quiet`;
  if (key === "next_step_overdue") return `${n} deals with an overdue next step`;
  if (key === "meddpicc") return `${n} deals with MEDDPICC to update`;
  if (key === "intent:signal") return `${n} buying signals`;
  const first = items[0];
  if (first.kind === "new_lead") return `${n} new leads · ${first.source.channel ?? "No channel"}`;
  if (first.kind === "step" && first.source.step) return `${n} ${STEP_WORDS[first.source.step.type] ?? "campaign"} steps · ${first.source.step.sequence_name}`;
  return `${n} items`;
}

/** Four or more of the same thing become one row, where the best-ranked of them would be. The rest stay as they are. */
export function groupQueue(items: QueueItem[], threshold = GROUP_AT): QueueEntry[] {
  const buckets = new Map<string, QueueItem[]>();
  for (const item of items) {
    if (item.groupKey) buckets.set(item.groupKey, [...(buckets.get(item.groupKey) ?? []), item]);
  }
  const placed = new Set<string>();
  const entries: QueueEntry[] = [];
  for (const item of items) {
    const members = item.groupKey ? buckets.get(item.groupKey) : undefined;
    if (!item.groupKey || !members || members.length < threshold) {
      entries.push({ type: "item", id: item.id, verb: item.verb, item });
    } else if (!placed.has(item.groupKey)) {
      placed.add(item.groupKey);
      entries.push({ type: "group", id: `group:${item.groupKey}`, verb: item.verb, key: item.groupKey, items: members, title: groupTitle(item.groupKey, members) });
    }
  }
  return entries;
}

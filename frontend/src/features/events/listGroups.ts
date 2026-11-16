import { STAGES } from "./labels";
import { humanise } from "./logistics/shared";

export interface EventGroup<T> {
  /** Stable, safe for an element id and for remembering a fold: "stage-quoted", "other-on-hold", "no-stage". */
  key: string;
  title: string;
  items: T[];
}

const slug = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "x";

/**
 * Every event goes in exactly one group: the six stages in order, then one "Other: <status>" group for each status this
 * screen has no stage for, then "No stage" for an event with no status at all. Nothing is ever filtered out.
 */
export function groupEvents<T extends { status?: string | null }>(items: T[]): EventGroup<T>[] {
  const known = new Map<string, T[]>(STAGES.map((stage) => [stage, []]));
  const other = new Map<string, T[]>();
  const none: T[] = [];
  for (const item of items) {
    const status = item.status?.trim() ?? "";
    if (!status) none.push(item);
    else if (known.has(status)) known.get(status)?.push(item);
    else other.set(status, [...(other.get(status) ?? []), item]);
  }
  const groups: EventGroup<T>[] = [...known].map(([stage, rows]) => ({ key: `stage-${slug(stage)}`, title: stage, items: rows }));
  for (const [status, rows] of other) groups.push({ key: `other-${slug(status)}`, title: `Other: ${humanise(status)}`, items: rows });
  if (none.length) groups.push({ key: "no-stage", title: "No stage", items: none });
  return groups.filter((group) => group.items.length > 0);
}

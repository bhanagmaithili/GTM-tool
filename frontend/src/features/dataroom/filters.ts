import type { LibraryItem } from "@/shared/api/generated/model";
import { KINDS } from "./kinds";

export type Sort = "recent" | "popular" | "az" | "oldest";
export type Audience = "all" | "shareable" | "internal";

/** The tabs that aren't a category. */
export const ALL = "all";
export const PLAYBOOK = "playbook";

export interface View {
  tab: string;
  q: string;
  stages: string[];
  audience: Audience;
  sort: Sort;
}

export const DEFAULT_VIEW: View = { tab: ALL, q: "", stages: [], audience: "all", sort: "recent" };

export const SORTS: { value: Sort; label: string }[] = [
  { value: "recent", label: "Newest" },
  { value: "popular", label: "Most used" },
  { value: "az", label: "A to Z" },
  { value: "oldest", label: "Oldest" },
];

export interface Labels {
  category: (value: string) => string;
  stage: (id: string) => string;
}

export function words(q: string): string[] {
  return q.toLowerCase().split(/\s+/).filter(Boolean);
}

function text(item: LibraryItem, labels: Labels): string {
  return [item.title, item.description ?? "", ...item.tags, labels.category(item.category), ...item.stages.map(labels.stage), KINDS[item.kind].label].join(" ").toLowerCase();
}

/** The search, stage and audience filters; the tab is applied after, so each tab can show how many match. */
export function refine(items: LibraryItem[], view: View, labels: Labels): LibraryItem[] {
  const terms = words(view.q);
  return items.filter(
    (item) =>
      (!view.stages.length || item.stages.some((stage) => view.stages.includes(stage))) &&
      (view.audience === "all" || item.internal === (view.audience === "internal")) &&
      (!terms.length || terms.every((term) => text(item, labels).includes(term))),
  );
}

export function inTab(items: LibraryItem[], tab: string): LibraryItem[] {
  return tab === ALL || tab === PLAYBOOK ? items : items.filter((item) => item.category === tab);
}

export function counts(items: LibraryItem[]): Record<string, number> {
  const out: Record<string, number> = { [ALL]: items.length };
  for (const item of items) out[item.category] = (out[item.category] ?? 0) + 1;
  return out;
}

const BY: Record<Sort, (a: LibraryItem, b: LibraryItem) => number> = {
  recent: (a, b) => b.created_at.localeCompare(a.created_at),
  oldest: (a, b) => a.created_at.localeCompare(b.created_at),
  popular: (a, b) => b.uses - a.uses || (b.last_used_at ?? "").localeCompare(a.last_used_at ?? "") || b.created_at.localeCompare(a.created_at),
  az: (a, b) => a.title.localeCompare(b.title, undefined, { sensitivity: "base" }),
};

/** Pinned items first, then the chosen order. */
export function sortItems(items: LibraryItem[], sort: Sort): LibraryItem[] {
  return [...items].sort((a, b) => Number(b.pinned) - Number(a.pinned) || BY[sort](a, b));
}

/** What a deal at this stage can use: items filed for the stage, pinned and most used first. */
export function forStage(items: LibraryItem[], stage: string | null | undefined, limit = 6): LibraryItem[] {
  if (!stage) return [];
  return sortItems(
    items.filter((item) => item.stages.includes(stage)),
    "popular",
  ).slice(0, limit);
}

import type { MyDayTab } from "./teamTypes";

export const TAB_LABELS: Record<MyDayTab, string> = { my_day: "My day", upcoming: "Upcoming", done: "Done", team: "Team" };

/** Team is for the Head of Marketing and admins only; everyone else never sees the tab. */
export const canSeeTeam = (role: string | null | undefined, isAdmin: boolean): boolean => role === "marketing_head" || isAdmin;

export function visibleTabs(leader: boolean): MyDayTab[] {
  return leader ? ["my_day", "upcoming", "done", "team"] : ["my_day", "upcoming", "done"];
}

/** The tab in the URL; anything unknown, or Team for a non-leader, is My day. */
export function parseTab(value: string | null, leader: boolean): MyDayTab {
  return visibleTabs(leader).find((tab) => tab === value) ?? "my_day";
}

/** Where the old Marketing Tasks page's links land: done tasks on Done, later ones on Upcoming, the rest on My day. ?task= is kept so the sheet still opens. */
export function tasksRedirectTarget(search: string): string {
  const params = new URLSearchParams(search);
  const tab: MyDayTab = params.get("status") === "done" ? "done" : params.get("due") === "later" ? "upcoming" : "my_day";
  const next = new URLSearchParams({ tab });
  const task = params.get("task");
  if (task) next.set("task", task);
  return `/marketing/my-day?${next.toString()}`;
}

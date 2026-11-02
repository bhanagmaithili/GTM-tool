export const TABS = ["overview", "activity", "outreach", "tasks"] as const;
export type Tab = (typeof TABS)[number];

// The tabs that moved: old links land where the content went.
const MOVED: Record<string, Tab> = { meetings: "activity", calls: "outreach", history: "overview" };

export function tabOf(param: string | null): Tab {
  if (TABS.includes(param as Tab)) return param as Tab;
  return MOVED[param ?? ""] ?? "overview";
}

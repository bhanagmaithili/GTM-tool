const TABS = ["overview", "prospects", "activity", "deals", "tasks"] as const;
export type AccountTab = (typeof TABS)[number];

/** Which tab a link means. Old links keep working: the meetings tab is Activity's meetings filter, and history is a sheet over the Overview. */
export function tabOf(param: string | null): AccountTab {
  if (param === "meetings") return "activity";
  return TABS.includes(param as AccountTab) ? (param as AccountTab) : "overview";
}

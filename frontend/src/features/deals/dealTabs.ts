/** The deal record's tabs. The pipeline's side panel adds Details, which the full page shows beside the tabs instead. */
export const DEAL_TABS = ["overview", "details", "cycle", "meddpicc", "activity", "meetings", "calls", "emails", "tasks", "documents", "history"] as const;
export type DealTab = (typeof DEAL_TABS)[number];

export function asDealTab(value: string | null | undefined, panel: boolean): DealTab {
  const tab = DEAL_TABS.find((candidate) => candidate === value);
  return !tab || (tab === "details" && !panel) ? "overview" : tab;
}

/** The deal after (or before) ``id`` in ``ids``, or null at either end or when ``id`` isn't there. */
export function stepFrom(ids: string[], id: string, offset: 1 | -1): string | null {
  const index = ids.indexOf(id);
  if (index < 0) return null;
  return ids[index + offset] ?? null;
}

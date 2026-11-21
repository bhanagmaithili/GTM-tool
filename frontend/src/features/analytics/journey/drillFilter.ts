import type { AnalyticsScope } from "../useAnalyticsScope";
import { scopeLabel } from "../useAnalyticsScope";

/** A figure on My numbers as a list on the Accounts, Prospects or Deals page: which figure, whose, and the period, all in the URL so it can be shared. */
export interface DrillFilter {
  key: string;
  user: string;
  days: number;
  from: string;
  to: string;
  /** The zone the days were counted in, when not the workspace's (the Sales review). */
  tz?: string;
}

export type DrillPage = "accounts" | "prospects" | "deals";

const KEYS = ["drill", "drill_user", "drill_days", "drill_from", "drill_to", "drill_tz"] as const;

/** Every figure that opens a list, the page it opens and what the chip calls it. The server holds the same keys (gtm/modules/analytics/drill.py). */
export const DRILLS: Record<string, { page: DrillPage; label: string; noun: string }> = {
  assigned: { page: "accounts", label: "Given to an SDR", noun: "account" },
  prospected: { page: "accounts", label: "Prospected", noun: "account" },
  touched: { page: "accounts", label: "Accounts touched", noun: "account" },
  reached: { page: "accounts", label: "Accounts reached", noun: "account" },
  responded: { page: "accounts", label: "Accounts that responded", noun: "account" },
  meeting: { page: "deals", label: "Meetings booked", noun: "deal" },
  demo_done: { page: "deals", label: "Demos held", noun: "deal" },
  qualified: { page: "deals", label: "Qualified", noun: "deal" },
  poc: { page: "deals", label: "POC", noun: "deal" },
  commercial: { page: "deals", label: "Commercial", noun: "deal" },
  won: { page: "deals", label: "Won", noun: "deal" },
  new_meetings: { page: "deals", label: "New meetings", noun: "deal" },
  team_new_accounts: { page: "accounts", label: "New accounts", noun: "account" },
  team_assigned: { page: "accounts", label: "Given to an SDR", noun: "account" },
  team_prospected: { page: "accounts", label: "Prospected", noun: "account" },
  team_touched: { page: "accounts", label: "Accounts the team touched", noun: "account" },
  team_reached: { page: "accounts", label: "Accounts the team reached", noun: "account" },
  team_responded: { page: "accounts", label: "Accounts that responded to the team", noun: "account" },
  team_meeting: { page: "deals", label: "Meeting booked", noun: "deal" },
  team_demo_done: { page: "deals", label: "Demo held", noun: "deal" },
  team_qualified: { page: "deals", label: "Qualified", noun: "deal" },
  team_poc: { page: "deals", label: "POC", noun: "deal" },
  team_commercial: { page: "deals", label: "Commercial", noun: "deal" },
  team_won: { page: "deals", label: "Won", noun: "deal" },
  team_people_reached: { page: "prospects", label: "People the team reached", noun: "person" },
  team_people_responded: { page: "prospects", label: "People who responded to the team", noun: "person" },
  team_people_positive: { page: "prospects", label: "People who replied positively to the team", noun: "person" },
  team_people_negative: { page: "prospects", label: "People who replied no or opted out to the team", noun: "person" },
  people_reached: { page: "prospects", label: "People reached", noun: "person" },
  people_responded: { page: "prospects", label: "People who responded", noun: "person" },
  people_positive: { page: "prospects", label: "People who replied positively", noun: "person" },
  people_negative: { page: "prospects", label: "People who replied no or opted out", noun: "person" },
};

export function readDrillFilter(params: URLSearchParams): DrillFilter | null {
  const key = params.get("drill");
  if (!key || !DRILLS[key]) return null;
  const days = Number(params.get("drill_days"));
  return { key, user: params.get("drill_user") ?? "", days: Number.isFinite(days) && days > 0 ? Math.floor(days) : 7, from: params.get("drill_from") ?? "", to: params.get("drill_to") ?? "", ...(params.get("drill_tz") ? { tz: params.get("drill_tz") as string } : {}) };
}

export function writeDrillFilter(params: URLSearchParams, filter: DrillFilter | null): URLSearchParams {
  for (const key of KEYS) params.delete(key);
  if (filter) {
    params.set("drill", filter.key);
    if (filter.user) params.set("drill_user", filter.user);
    if (filter.from && filter.to) {
      params.set("drill_from", filter.from);
      params.set("drill_to", filter.to);
    } else params.set("drill_days", String(filter.days));
    if (filter.tz) params.set("drill_tz", filter.tz);
  }
  return params;
}

/** The same filter as query parameters for the list endpoints. */
export function drillQuery(filter: DrillFilter | null): { drill?: string; drill_user?: string; drill_days?: number; drill_from?: string; drill_to?: string; drill_tz?: string } {
  if (!filter) return {};
  const custom = filter.from && filter.to;
  return { drill: filter.key, ...(filter.user ? { drill_user: filter.user } : {}), ...(custom ? { drill_from: filter.from, drill_to: filter.to } : { drill_days: filter.days }), ...(filter.tz ? { drill_tz: filter.tz } : {}) };
}

/** The link a figure on My numbers opens: its page, everyone's rows (the list is the figure's own, not the viewer's), and the figure's period. Nothing for a figure with no list, or a zero unless ``always`` (the list then says it is empty). */
export function drillLink(key: string, scope: Pick<AnalyticsScope, "windowDays" | "from" | "to">, count: number, always = false): string | undefined {
  const drill = DRILLS[key];
  if (!drill || !(count > 0 || always)) return undefined;
  const filter: DrillFilter = { key, user: "", days: scope.windowDays, from: scope.from, to: scope.to };
  const base = new URLSearchParams({ mine: "0", ...(drill.page === "deals" ? { view: "table" } : {}) });
  return `/${drill.page}?${writeDrillFilter(base, filter).toString()}`;
}

/** The list one person's figure on the funnel opens: the same page and ids as their My numbers figure, for that person and the period. */
export function drillLinkFor(key: string, userId: string, scope: Pick<AnalyticsScope, "windowDays" | "from" | "to" | "tz">, count: number): string | undefined {
  const drill = DRILLS[key];
  if (!drill || !(count > 0)) return undefined;
  const base = new URLSearchParams({ mine: "0", ...(drill.page === "deals" ? { view: "table" } : {}) });
  return `/${drill.page}?${writeDrillFilter(base, { key, user: userId, days: scope.windowDays, from: scope.from, to: scope.to, tz: scope.tz }).toString()}`;
}

export function describeDrill(filter: DrillFilter): string {
  const when = scopeLabel({ windowDays: filter.days, from: filter.from, to: filter.to, reps: [], geo: [] });
  return `${DRILLS[filter.key]?.label ?? filter.key} · ${when}`;
}

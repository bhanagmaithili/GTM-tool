/** A Quota figure's list on the Meetings and Deals pages: which figure, whose, and the period, all in the URL so it can be shared. */
export type PlanPeriod = "week" | "month" | "quarter";

export interface PlanFilter {
  plan: string;
  user: string;
  period: PlanPeriod;
  on: string;
}

const KEYS = ["plan", "plan_user", "plan_period", "plan_on"] as const;

export const MEETING_LISTS: Record<string, string> = {
  counted: "Meetings behind the points",
  pending: "First meetings waiting on the AE's call (points pending)",
  qualified: "Qualified first meetings",
  self_sourced: "Qualified first meetings sourced by the AE",
  marked: "First meetings marked qualified or not",
  waiting: "First meetings waiting on the AE's call",
  waiting_all: "Every first meeting waiting on an AE's call",
  waiting_no_sdr: "Waiting first meetings with no SDR",
  held: "Held client meetings",
  roi_review: "ROI reviews",
};

export const DEAL_LISTS: Record<string, string> = {
  won: "Deals won that count toward quota",
  won_no_amount: "Deals won with no amount",
  open_qualified: "Open qualified pipeline",
  new_qualified: "New qualified pipeline",
  pipeline_this: "Qualified pipeline closing this quarter",
  pipeline_next: "Qualified pipeline closing next quarter",
  pipeline_later: "Qualified pipeline closing after next quarter",
  pipeline_unscheduled: "Qualified deals with no close date",
  pipeline_past: "Qualified deals whose close date has passed",
};

export function readPlanFilter(params: URLSearchParams): PlanFilter | null {
  const plan = params.get("plan");
  if (!plan) return null;
  return { plan, user: params.get("plan_user") ?? "", period: params.get("plan_period") === "quarter" ? "quarter" : params.get("plan_period") === "week" ? "week" : "month", on: params.get("plan_on") ?? "" };
}

/** The same filter as query parameters for the list endpoints (the quarter is the deals' default, so it is always sent). */
export function planQuery(filter: PlanFilter | null): { plan?: string; plan_user?: string; plan_period?: PlanPeriod; plan_on?: string } {
  if (!filter) return {};
  return { plan: filter.plan, ...(filter.user ? { plan_user: filter.user } : {}), plan_period: filter.period, ...(filter.on ? { plan_on: filter.on } : {}) };
}

export function writePlanFilter(params: URLSearchParams, filter: PlanFilter | null): URLSearchParams {
  for (const key of KEYS) params.delete(key);
  if (filter) {
    params.set("plan", filter.plan);
    if (filter.user) params.set("plan_user", filter.user);
    params.set("plan_period", filter.period);
    if (filter.on) params.set("plan_on", filter.on);
  }
  return params;
}

/** A link to a figure's meetings: Past, the whole team's calendar, because the list is the figure's own and not the viewer's. */
export function meetingsLink(plan: string, user: string, period: PlanPeriod, on = ""): string {
  return `/meetings?${writePlanFilter(new URLSearchParams({ view: "past", scope: "team" }), { plan, user, period, on }).toString()}`;
}

export function dealsLink(plan: string, user: string, period: PlanPeriod): string {
  return `/deals?${writePlanFilter(new URLSearchParams({ mine: "0", view: "table" }), { plan, user, period, on: "" }).toString()}`;
}

export function describePlanFilter(filter: PlanFilter, labels: Record<string, string>, who?: string): string {
  const scope = filter.plan === "waiting_all" || filter.plan === "waiting_no_sdr" ? "" : who ? ` · ${who}` : "";
  const when = filter.plan.startsWith("waiting") || filter.plan.startsWith("pipeline_") || filter.plan === "open_qualified" ? "" : ` · ${filter.on || (filter.period === "quarter" ? "this quarter" : filter.period === "week" ? "this week" : "this month")}`;
  return `${labels[filter.plan] ?? filter.plan}${scope}${when}`;
}

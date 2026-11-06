/**
 * Reads from the classic analytics, so My day shows exactly the numbers the
 * daily pod report, the weekly report and the Analytics page show: those
 * definitions (what a dial, a connect and a sent email are) were argued over
 * and settled there. Moves to /api/v2 with the Analytics module.
 */
import { apiFetch } from "./http";

export interface ScorecardMetric {
  key: string;
  label: string;
  value: number;
  target: number | null;
  attainment: number | null;
  rag: "green" | "amber" | "red" | null;
}

export interface Scorecard {
  header: { period_label: string; period_start: string; period_end: string; overall_attainment: number; overall_rag: string };
  activity: { metrics: ScorecardMetric[] };
  outcomes: { metrics: ScorecardMetric[] };
}

/** One person's week (or month) against their role's targets. */
export function scorecard(repId: string, period: "week" | "month", anchor?: string) {
  const query = new URLSearchParams({ rep_id: repId, period, ...(anchor ? { anchor } : {}) });
  return apiFetch<Scorecard>(`/api/v1/performance/scorecard?${query}`);
}

/** Several people's numbers for just the metrics a team table shows, in one call (the full scorecard is thirty queries each). */
export function scorecards(repIds: string[], period: "week" | "month", keys?: string[]) {
  const query = new URLSearchParams({ period });
  repIds.forEach((id) => query.append("rep_id", id));
  keys?.forEach((key) => query.append("key", key));
  return apiFetch<{ rep_id: string; metrics: ScorecardMetric[] }[]>(`/api/v1/performance/scorecards?${query}`);
}

/** Your calls since the daily report's cut-off, the same day the pod report counts. */
export function callsToday() {
  return apiFetch<{ total: number; timezone: string; cutoff: string }>("/api/v1/activities/me/calls-today");
}

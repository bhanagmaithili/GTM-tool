/**
 * The Sales Analytics dashboard from the classic /api/v1/analytics endpoints.
 *
 * These numbers come from the one metric dictionary the daily pod report and
 * the weekly report also use (app/services/performance_metrics.py,
 * metric_definitions.py), so the page and the emails never disagree. They move
 * to /api/v2 together with those reports (docs/rewrite/PLAN.md, phase 5).
 */
import { apiFetch } from "./http";

/** The page's filters as the classic endpoints take them. */
export interface DashboardScope {
  windowDays: number;
  from?: string;
  to?: string;
  reps: string[];
  geo: string[];
  /** The viewer's own time zone: only the Sales review sets it. */
  tz?: string;
}

export function scopeQuery(scope: DashboardScope, extra: Record<string, string | number | boolean | undefined> = {}): string {
  const query = new URLSearchParams();
  if (scope.from && scope.to) {
    query.set("from_date", scope.from);
    query.set("to_date", scope.to);
  }
  query.set("window_days", String(scope.windowDays));
  scope.reps.forEach((id) => query.append("rep_id", id));
  scope.geo.forEach((geo) => query.append("geography", geo));
  if (scope.tz) query.set("tz", scope.tz);
  for (const [key, value] of Object.entries(extra)) if (value !== undefined) query.set(key, String(value));
  return query.toString();
}

export const MILESTONES = ["demo_scheduled", "demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "workshop_msa", "closed_won"] as const;
export type Milestone = (typeof MILESTONES)[number];

export interface MilestoneDeal {
  milestone_key: Milestone;
  deal_id?: string | null;
  deal_name: string;
  company_name: string | null;
  reached_at: string;
  close_date_est: string | null;
  deal_value: number | null;
  assigned_ae: string | null;
  assigned_sdr: string | null;
  meeting_booked_with: string | null;
  events: string[];
  is_marketing_lead: boolean;
}

export interface DashboardSummary extends Record<`${Milestone}_count` | `prev_${Milestone}_count`, number> {
  pipeline_amount: number;
  weighted_pipeline_amount: number;
  forecast_amount: number;
  active_deals: number;
  average_deal_size: number;
  overdue_close_count: number;
  missing_close_date_count: number;
  stale_deal_count: number;
  closed_won_value: number;
  prev_closed_won_value: number;
  milestone_deals: MilestoneDeal[];
}

/** One rep's numbers in the window; `prev_*` are the same numbers for the period before. */
export interface RepActivity {
  key: string;
  user_id: string;
  rep_name: string;
  role: string;
  calls: number;
  connected_calls: number;
  live_calls: number;
  emails: number;
  manual_emails: number;
  instantly_emails: number;
  email_opens: number;
  email_replies: number;
  linkedin_reachouts: number;
  linkedin_accepted: number;
  linkedin_meeting_booked: number;
  email_meeting_booked: number;
  call_meeting_booked: number;
  meetings: number;
  total: number;
  active_deals: number;
  pipeline_amount: number;
  meetings_next_1w: number;
  meetings_next_2w: number;
  meetings_beyond_2w: number;
  direct_sql: number;
  demos_scheduled: number;
  demos_done: number;
  demos_converted: number;
  ae_demos_scheduled: number;
  ae_demos_done: number;
  ae_demos_converted: number;
  call_first_attempt: number;
  call_second_plus: number;
  email_first_attempt: number;
  email_min_3_attempts: number;
  linkedin_connection_requested: number;
  linkedin_intro_msg: number;
  linkedin_followup_msg: number;
  total_prospects: number;
  total_mobile_numbers: number;
  demos_rescheduled: number;
  prev_total: number;
  prev_calls: number;
  prev_connected_calls: number;
  prev_live_calls: number;
  prev_emails: number;
  prev_linkedin_reachouts: number;
  prev_meetings: number;
}

export interface ActivityBucket {
  week_key: string;
  label: string;
  week_start: string;
  week_end: string;
  emails: number;
  manual_emails: number;
  instantly_emails: number;
  calls: number;
  connected_calls: number;
  live_calls: number;
  linkedin_reachouts: number;
  meetings: number;
  total: number;
}

export interface RepWeekly {
  key: string;
  user_id: string;
  rep_name: string;
  active_deals: number;
  pipeline_amount: number;
  totals: RepActivity;
  weeks: ActivityBucket[];
}

export interface StageAmount {
  key: string;
  label: string;
  color: string;
  deal_count: number;
  amount: number;
  weighted_amount: number;
}

export interface OwnerPipeline {
  key: string;
  user_id: string | null;
  rep_name: string;
  deal_count: number;
  amount: number;
  weighted_amount: number;
  stages: StageAmount[];
}

export interface StageVelocity {
  key: string;
  label: string;
  color: string;
  deal_count: number;
  average_days_in_stage: number;
  stale_deals: number;
}

export interface PeriodAmount {
  key: string;
  label: string;
  deal_count: number;
  amount: number;
  weighted_amount: number;
}

export interface MonthlyFunnel {
  month_key: string;
  label: string;
  demo_done: number;
  poc_agreed: number;
  poc_wip: number;
  poc_done: number;
  closed_won: number;
}

type Targets = Partial<Record<"calls_connected" | "emails_sent" | "demos_booked" | "demos_done" | "pocs_procured", number>>;

export interface SalesDashboard {
  generated_at: string;
  window_days: number;
  from_date: string;
  to_date: string;
  activity_bucket_granularity: "day" | "week";
  summary: DashboardSummary;
  rep_activity: RepActivity[];
  rep_weekly_activity: RepWeekly[];
  pipeline_by_stage: StageAmount[];
  pipeline_by_owner: OwnerPipeline[];
  velocity_by_stage: StageVelocity[];
  forecast_by_month: PeriodAmount[];
  forecast_by_week: PeriodAmount[];
  monthly_unique_funnel: MonthlyFunnel[];
  quota: {
    configured: boolean;
    /** Keyed by role ("sdr", "ae") or by a user's id for a personal target. */
    weekly_targets: Record<string, Targets>;
    monthly_targets: Record<string, Targets>;
    team_weekly_targets: Targets;
    team_monthly_targets: Targets;
  };
  meeting_bucket_totals: Record<"meetings_next_1w" | "meetings_next_2w" | "meetings_beyond_2w" | "direct_sql" | "demo_rescheduled", number>;
}

/** Everything the Overview, Team and Accounts views read, cached for 45 seconds unless `refresh`. */
export function salesDashboard(scope: DashboardScope, refresh = false) {
  return apiFetch<SalesDashboard>(`/api/v1/analytics/sales-dashboard?${scopeQuery(scope, { force_refresh: refresh || undefined })}`);
}

export interface Pod {
  key: string;
  label: string;
  rep_ids: string[];
  ae_rep_ids: string[];
  reps: { id: string; name: string; email: string; role: string; is_ae: boolean }[];
}

/** The US and Rest-of-World pod rosters (app/core/pods.py), the same ones the pod reports use. */
export function listPods() {
  return apiFetch<Pod[]>("/api/v1/performance/pods");
}

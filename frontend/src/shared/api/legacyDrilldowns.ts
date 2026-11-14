/**
 * The records behind a Sales Analytics number, from the classic /api/v1/analytics
 * endpoints (the same metric dictionary the reports use; see legacyDashboard.ts).
 */
import { apiFetch } from "./http";
import { scopeQuery, type DashboardScope } from "./legacyDashboard";

export type ActivityMetric =
  | "emails"
  | "manual_emails"
  | "instantly_emails"
  | "email_replies"
  | "calls"
  | "connected_calls"
  | "live_calls"
  | "linkedin_reachouts"
  | "meetings"
  | "unassigned_meetings"
  | "total"
  | "demos_scheduled"
  | "demos_done"
  | "demos_converted"
  | "ae_demos_scheduled"
  | "ae_new_meetings"
  | "ae_demos_done"
  | "ae_demos_converted"
  | "either_demos_done"
  | "either_demos_converted";

export interface ActivityRow {
  id: string;
  kind: "activity" | "meeting";
  activity_type: string;
  occurred_at: string;
  rep_user_id: string | null;
  rep_name: string;
  source: string | null;
  source_label: string | null;
  subject: string | null;
  direction: string | null;
  from_email: string | null;
  to_email: string | null;
  call_outcome: string | null;
  call_duration: number | null;
  connected: boolean | null;
  contact_name: string | null;
  contact_email: string | null;
  company_name: string | null;
  deal_name: string | null;
  deal_id: string | null;
  company_id: string | null;
  email_body: string | null;
  ae_name: string | null;
  sdr_name: string | null;
  /** Why the SDR is credited with a booked meeting (deal's SDR, or the account's). */
  credit_reason?: string | null;
}

export interface ActivityPage {
  generated_at: string;
  metric: string;
  rep_name: string | null;
  returned_count: number;
  has_more: boolean;
  limit: number;
  offset: number;
  rows: ActivityRow[];
}

/** The latest source rows behind one rep's activity number: a sampled, paged check of what was counted. */
export function activityRows(metric: ActivityMetric, repId: string, scope: DashboardScope, offset = 0) {
  const query = scopeQuery({ ...scope, reps: [] }, { metric, rep_id: repId || undefined, limit: 50, offset });
  return apiFetch<ActivityPage>(`/api/v1/analytics/sales-activity-drilldown?${query}`);
}

export interface BucketDeal {
  deal_id: string;
  deal_name: string;
  ae_name: string;
  sdr_name: string;
  date_of_meeting: string | null;
  meeting_booked_with: string | null;
  events: string[];
  is_marketing_lead: boolean;
}

/** The demos booked in the period in one bucket (next week, 1–2 weeks, later, Direct SQL, rescheduled), for the page's filters or one rep. */
export function meetingBucketDeals(bucket: string, scope: DashboardScope, userIds: string[] = []) {
  const query = new URLSearchParams(scopeQuery(scope, { bucket }));
  userIds.forEach((id) => query.append("user_id", id));
  return apiFetch<{ deals: BucketDeal[] }>(`/api/v1/analytics/meeting-bucket-deals?${query}`);
}

export interface OpenDeal {
  deal_id: string;
  deal_name: string;
  stage: string;
  stage_label: string;
  deal_value: number;
  ae_name: string | null;
}

/** One rep's open deals (as their AE), within the page's geography. */
export function repPipelineDeals(userId: string, geo: string[]) {
  const query = new URLSearchParams({ user_id: userId });
  geo.forEach((g) => query.append("geography", g));
  return apiFetch<OpenDeal[]>(`/api/v1/analytics/pipeline-deals?${query}`);
}

export interface BookedFromDeal {
  deal_id: string;
  deal_name: string;
  meeting_booked_with: string | null;
  meeting_booked_from: string | null;
  ae_name: string | null;
  sdr_name: string | null;
}

/** The meetings one rep booked through a channel in the period. */
export function meetingsBookedFrom(channel: "Email" | "LinkedIn" | "Call", userId: string, scope: DashboardScope) {
  return apiFetch<BookedFromDeal[]>(`/api/v1/analytics/meeting-booked-from-deals?${scopeQuery({ ...scope, reps: [] }, { channel, user_id: userId })}`);
}

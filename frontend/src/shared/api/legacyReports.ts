/**
 * Scheduled reports on the classic backend: the US and ROW pod call reports,
 * the weekly CRM digest and the weekly team activity report, plus on-demand
 * previews and sends. Pod reports need Manage reports; the rest need an admin.
 */
import { apiFetch } from "./http";

export interface Schedule {
  enabled: boolean;
  recipients: string[];
  send_timezone: string;
  send_hour: number;
  send_minute: number;
  send_days: string[];
  nonprod_scheduled_enabled: boolean;
  nonprod_recipients: string[];
  last_scheduled_send_key?: string | null;
  last_scheduled_send_at?: string | null;
}

/** The pod call report adds the business-day cutoff and the weekly roll-up. */
export interface PodSchedule extends Schedule {
  cutoff_timezone: string;
  cutoff_hour: number;
  cutoff_minute: number;
  report_label_timezone: string;
  weekly_report_day: string;
  skip_weekends: boolean;
  /** US pod only: its email also carries the India pod's section, on the US sales day, to both lists; the India pod's own email is paused. */
  include_india?: boolean;
}

export type ReportKey = "us" | "india" | "digest" | "activity";

const PATHS: Record<ReportKey, string> = {
  us: "/api/v1/settings/sales-report",
  india: "/api/v1/settings/sales-report/india",
  digest: "/api/v1/settings/weekly-digest",
  activity: "/api/v1/settings/team-activity-report",
};

export const reportSchedule = <T extends Schedule>(report: ReportKey) => apiFetch<T>(PATHS[report]);
export const setReportSchedule = <T extends Schedule>(report: ReportKey, changes: Partial<T>) => apiFetch<T>(PATHS[report], { method: "PATCH", body: JSON.stringify(changes) });

/** One line per recipient: "sent", or why not ("failed", "blocked", "not_configured", …). */
export interface SendResult {
  to?: string;
  status: string;
  error?: string;
}

export interface Sent {
  recipients?: string[];
  send_results?: SendResult[];
}

export type PodPeriod = "daily" | "weekly" | "month_to_date" | "prior_quarter" | "custom";

export interface PodRun {
  report_type: PodPeriod;
  report_date: string;
  period_start: string;
  period_end: string;
  subject: string;
  recipients: string[];
  rows: { rep_name: string; calls: number; connected_calls: number; meetings_booked_calls: number }[];
}

export interface PodQuery {
  pod: "us" | "india";
  period: PodPeriod;
  date?: string;
  start?: string;
  end?: string;
}

function podPath(q: PodQuery, send: boolean, recipient?: string): string {
  const params = new URLSearchParams({ report_type: q.period });
  if (q.date) params.set("date", q.date);
  if (q.start) params.set("period_start", q.start);
  if (q.end) params.set("period_end", q.end);
  if (recipient) params.set("recipient", recipient);
  return `/api/v1/sales-reports/${q.pod}-pod-call-report${send ? "/send" : ""}?${params}`;
}

/** What the pod report would say for a period, without sending it. */
export const previewPodReport = (q: PodQuery) => apiFetch<PodRun>(podPath(q, false));

/** Email that report to one person, or with no recipient to the report's list (the allowlist outside production). */
export const sendPodReport = (q: PodQuery, recipient?: string) => apiFetch<PodRun & Sent>(podPath(q, true, recipient), { method: "POST" });

export interface DigestPreview {
  period_start: string;
  period_end: string;
  subject: string;
  /** The email as it would arrive. */
  html_body: string;
  stage_changes: number;
  account_status_changes: number;
  prospect_dnd: number;
  imports: number;
}

export interface Days {
  start: string;
  end: string;
}

const days = (period: Days) => new URLSearchParams({ period_start: period.start, period_end: period.end });

/** The weekly digest as it would go out now, or for the days given. */
export const previewDigest = (period?: Days) => apiFetch<DigestPreview>(`/api/v1/sales-reports/weekly-digest${period ? `?${days(period)}` : ""}`);

/** Email the digest to one person, or with no recipient to its list. Admins. */
export const sendDigest = (recipient?: string) =>
  apiFetch<Sent>(`/api/v1/sales-reports/weekly-digest/send${recipient ? `?recipient=${encodeURIComponent(recipient)}` : ""}`, { method: "POST" });

/** A copy of the team activity report to you alone. */
export const sendTeamActivityTest = () => apiFetch<Sent & { recipient?: string }>("/api/v1/settings/team-activity-report/send-test", { method: "POST" });

export interface TeamActivityRun {
  period_start: string;
  period_end: string;
  subject: string;
  rows: { rep_name: string; calls: number; connected_calls: number; emails_sent: number; replies: number; linkedin: number }[];
}

/** The classic team activity report's numbers for some days, to set beside the rebuilt report's. Admins. */
export const previewTeamActivity = (period: Days) => apiFetch<TeamActivityRun>(`/api/v1/sales-reports/team-activity-report?${days(period)}`);

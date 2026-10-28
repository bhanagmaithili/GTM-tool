/**
 * Workspace settings still served by the classic /api/v1/settings and
 * /api/v1/performance/settings endpoints: analytics targets and stage limits,
 * meeting prep. Pipeline lanes moved to /api/v2/settings/pipeline, role
 * permissions to /api/v2/access. The server checks who may change each one.
 */
import { apiFetch } from "./http";

const patch = (body: unknown) => ({ method: "PATCH", body: JSON.stringify(body) });

// ── Analytics settings ──────────────────────────────────────────────────────

export type TargetMetric = "calls_connected" | "emails_sent" | "demos_booked" | "demos_done" | "pocs_procured";
export type Targets = Partial<Record<TargetMetric, number>>;

export interface AnalyticsSettings {
  weekly_targets: Record<string, Targets>;
  monthly_targets: Record<string, Targets>;
  stuck_thresholds_days: Record<string, number>;
  stage_probabilities: Record<string, number>;
  workspace_timezone: string;
  /** Scorecard colours, as shares of target: green from green_min, amber from amber_min. */
  rag_bands?: { green_min: number; amber_min: number };
  stage_change_alert_emails?: string[];
  [key: string]: unknown;
}

export const analyticsSettings = () => apiFetch<AnalyticsSettings>("/api/v1/performance/settings");
/** Admins. The server merges top-level keys, so send each changed key whole. */
export const setAnalyticsSettings = (changes: Partial<AnalyticsSettings>) =>
  apiFetch<AnalyticsSettings>("/api/v1/performance/settings", { method: "PUT", body: JSON.stringify(changes) });

// ── Meeting prep ────────────────────────────────────────────────────────────

export interface MeetingPrep {
  enabled: boolean;
  send_mode: "hours_before" | "daily_time";
  /** HH:MM, in `timezone`. */
  send_time: string;
  timezone: string;
  send_hours_before: number;
  generate_hours_before: number;
  auto_generate_if_missing: boolean;
}

export const meetingPrep = () => apiFetch<MeetingPrep>("/api/v1/settings/pre-meeting-automation");
export const setMeetingPrep = (settings: MeetingPrep) => apiFetch<MeetingPrep>("/api/v1/settings/pre-meeting-automation", patch(settings));
export const runMeetingPrep = () =>
  apiFetch<{ checked: number; generated: number; emailed: number; skipped: number }>("/api/v1/settings/pre-meeting-automation/run-now", { method: "POST" });

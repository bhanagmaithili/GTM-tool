/**
 * Workspace settings still served by the classic /api/v1/settings and
 * /api/v1/performance/settings endpoints: pipeline lanes and funnel groups,
 * analytics targets and stage limits, role permissions, outreach AI, meeting
 * prep and Zippy's prompt. The server checks who may change each one.
 */
import { apiFetch } from "./http";

const patch = (body: unknown) => ({ method: "PATCH", body: JSON.stringify(body) });

// ── Pipeline ────────────────────────────────────────────────────────────────

export interface Lane {
  id: string;
  label: string;
  group: "active" | "closed";
  /** A hex colour, as stored. */
  color: string;
}

export const dealLanes = () => apiFetch<{ stages: Lane[] }>("/api/v1/settings/deal-stages");
/** Refused while a removed lane still holds deals; the message names them. New lanes get an id from their label. */
export const setDealLanes = (stages: Lane[]) => apiFetch<{ stages: Lane[] }>("/api/v1/settings/deal-stages", patch({ stages }));
export const prospectLanes = () => apiFetch<{ stages: Lane[] }>("/api/v1/settings/prospect-stages");
export const setProspectLanes = (stages: Lane[]) => apiFetch<{ stages: Lane[] }>("/api/v1/settings/prospect-stages", patch({ stages }));

export interface FunnelBuckets {
  active: string[];
  inactive: string[];
  tofu: string[];
  mofu: string[];
  bofu: string[];
  visible_cards: string[];
}

export interface PipelineSummary {
  deal: FunnelBuckets;
  prospect: FunnelBuckets;
}

/** The whole funnel config; saved back whole so no bucket is lost. */
export const pipelineSummary = () => apiFetch<PipelineSummary>("/api/v1/settings/pipeline-summary");
export const setPipelineSummary = (config: PipelineSummary) => apiFetch<PipelineSummary>("/api/v1/settings/pipeline-summary", patch(config));

// ── Analytics settings ──────────────────────────────────────────────────────

export type TargetMetric = "calls_connected" | "emails_sent" | "demos_booked" | "demos_done" | "pocs_procured";
export type Targets = Partial<Record<TargetMetric, number>>;

export interface AnalyticsSettings {
  weekly_targets: Record<string, Targets>;
  monthly_targets: Record<string, Targets>;
  stuck_thresholds_days: Record<string, number>;
  stage_probabilities: Record<string, number>;
  workspace_timezone: string;
  incentive_targets?: { week?: number; month?: number; quarter?: number; per_rep?: Record<string, unknown> };
  /** Scorecard colours, as shares of target: green from green_min, amber from amber_min. */
  rag_bands?: { green_min: number; amber_min: number };
  stage_change_alert_emails?: string[];
  [key: string]: unknown;
}

export const analyticsSettings = () => apiFetch<AnalyticsSettings>("/api/v1/performance/settings");
/** Admins. The server merges top-level keys, so send each changed key whole. */
export const setAnalyticsSettings = (changes: Partial<AnalyticsSettings>) =>
  apiFetch<AnalyticsSettings>("/api/v1/performance/settings", { method: "PUT", body: JSON.stringify(changes) });

// ── Roles ───────────────────────────────────────────────────────────────────

export type Power = "crm_import" | "prospect_migration" | "manage_team" | "run_pre_meeting_intel" | "manage_reports";
export type RolePowers = Record<"ae" | "sdr" | "marketing" | "agency", Record<Power, boolean>>;

export const rolePowers = () => apiFetch<RolePowers>("/api/v1/settings/role-permissions");
export const setRolePowers = (powers: RolePowers) => apiFetch<RolePowers>("/api/v1/settings/role-permissions", patch(powers));

// ── Outreach AI ─────────────────────────────────────────────────────────────

export type Channel = "email" | "call" | "linkedin";

export interface StepTemplate {
  step_number: number;
  channel: Channel;
  label: string;
  goal: string;
  subject_hint?: string | null;
  body_template?: string | null;
  prompt_hint?: string | null;
}

export interface OutreachContent {
  general_prompt: string;
  linkedin_prompt: string;
  step_templates: StepTemplate[];
}

export interface OutreachTiming {
  step_delays: number[];
  steps_count: number;
  steps: { step_number: number; day: number; channel: Channel }[];
}

export const outreachContent = () => apiFetch<OutreachContent>("/api/v1/settings/outreach-content");
export const setOutreachContent = (content: OutreachContent) => apiFetch<OutreachContent>("/api/v1/settings/outreach-content", patch(content));
export const outreachTiming = () => apiFetch<OutreachTiming>("/api/v1/settings/outreach");
export const setOutreachTiming = (steps: OutreachTiming["steps"]) => apiFetch<OutreachTiming>("/api/v1/settings/outreach", patch({ steps }));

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

// ── Zippy ───────────────────────────────────────────────────────────────────

export const zippyPrompt = () => apiFetch<{ prompt: string; is_default: boolean }>("/api/v1/settings/zippy-system-prompt");
/** An empty prompt puts the built-in one back. */
export const setZippyPrompt = (prompt: string) => apiFetch<{ prompt: string; is_default: boolean }>("/api/v1/settings/zippy-system-prompt", patch({ prompt }));

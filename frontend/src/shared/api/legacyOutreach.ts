/**
 * Bridge to the classic /api/v1 writes behind sequences and the AI outreach sequence.
 *
 * The classic server owns the step tasks (each step lands in the rep's Tasks
 * queue), the one-active-enrollment rule, the stop rule (no outreach to a DNC,
 * bounced, unsubscribed or booked prospect), and the Instantly campaigns.
 * Each function goes when its write moves to /api/v2 (docs/rewrite/PLAN.md §7.2).
 */
import { apiFetch } from "./http";

export interface SequenceStepDraft {
  type: "email" | "call" | "linkedin";
  /** Minutes after the previous step is done (after enrolling, for step 1). */
  delay_minutes: number;
  send_via?: "personal" | "instantly" | null;
  instantly_campaign_id?: string | null;
  linkedin_category?: "dm" | "follow_up" | "inmail" | null;
}

export interface SequenceWrite {
  name: string;
  shared: boolean;
  steps: SequenceStepDraft[];
}

export function createSequence(sequence: SequenceWrite) {
  return apiFetch<{ id: string }>("/api/v1/sequences", { method: "POST", body: JSON.stringify(sequence) });
}

/** Replaces the steps in place, so open step tasks keep their link; tasks on removed trailing steps close. */
export function updateSequence(sequenceId: string, sequence: SequenceWrite) {
  return apiFetch<{ id: string }>(`/api/v1/sequences/${sequenceId}`, { method: "PUT", body: JSON.stringify(sequence) });
}

/** Refused (409) once anyone has been enrolled. */
export function deleteSequence(sequenceId: string) {
  return apiFetch<void>(`/api/v1/sequences/${sequenceId}`, { method: "DELETE" });
}

/** Creates step 1's task, due after its delay. 409 when they're already in a sequence. */
export function enrollProspect(prospectId: string, sequenceId: string) {
  return apiFetch<{ id: string }>("/api/v1/sequences/enroll", {
    method: "POST",
    body: JSON.stringify({ contact_id: prospectId, sequence_id: sequenceId }),
  });
}

/** Takes them out; the open step task is dismissed. */
export function unenroll(enrollmentId: string) {
  return apiFetch<void>(`/api/v1/sequences/enrollments/${enrollmentId}`, { method: "DELETE" });
}

/** An Instantly email step: adds them to the step's campaign; the task completes when Instantly confirms the send. */
export function addStepToInstantly(taskId: string) {
  return apiFetch<{ added: boolean }>(`/api/v1/sequences/tasks/${taskId}/instantly-add`, { method: "POST" });
}

export interface InstantlyCampaign {
  id: string;
  name: string;
  status?: number | string | null;
}

/** The live campaign list from Instantly (not stored in the CRM). */
export function listInstantlyCampaigns() {
  return apiFetch<{ campaigns: InstantlyCampaign[] }>("/api/v1/outreach/instantly/campaigns");
}

// The AI sequence: drafted per prospect, launched as its own Instantly campaign.

/** Drafts (or redrafts) the prospect's AI sequence. Refused after launch. */
export function generateAiSequence(prospectId: string) {
  return apiFetch<{ id: string }>(`/api/v1/outreach/generate/${prospectId}`, { method: "POST" });
}

export type AiSequenceFields = Partial<Record<"email_1" | "email_2" | "email_3" | "subject_1" | "subject_2" | "subject_3" | "linkedin_message", string>>;

/** The first three emails also live on the sequence row, which older readers use. */
export function updateAiSequence(sequenceId: string, fields: AiSequenceFields) {
  return apiFetch<unknown>(`/api/v1/outreach/sequences/${sequenceId}`, { method: "PATCH", body: JSON.stringify(fields) });
}

export interface AiStepWrite {
  channel?: "email" | "call" | "linkedin";
  subject?: string | null;
  body?: string;
  /** The day it goes out, counted from launch. */
  delay_value?: number;
  delay_unit?: string;
}

export function updateAiStep(stepId: string, fields: AiStepWrite) {
  return apiFetch<unknown>(`/api/v1/outreach/steps/${stepId}`, { method: "PATCH", body: JSON.stringify(fields) });
}

export function addAiStep(sequenceId: string, step: AiStepWrite & { step_number: number; body: string }) {
  return apiFetch<unknown>(`/api/v1/outreach/sequences/${sequenceId}/steps`, { method: "POST", body: JSON.stringify({ variants: null, ...step }) });
}

export function deleteAiStep(stepId: string) {
  return apiFetch<unknown>(`/api/v1/outreach/steps/${stepId}`, { method: "DELETE" });
}

/** Creates and starts a one-prospect Instantly campaign. Refused for parked accounts and stopped prospects. */
export function launchAiSequence(sequenceId: string, sendingAccount: string) {
  return apiFetch<{ instantly_campaign_id: string; steps_count: number }>(`/api/v1/outreach/launch/${sequenceId}`, {
    method: "POST",
    body: JSON.stringify({ sending_account: sendingAccount }),
  });
}

export function pauseAiSequence(sequenceId: string) {
  return apiFetch<unknown>(`/api/v1/outreach/pause/${sequenceId}`, { method: "POST" });
}

export function resumeAiSequence(sequenceId: string) {
  return apiFetch<unknown>(`/api/v1/outreach/resume/${sequenceId}`, { method: "POST" });
}

export interface CampaignSync {
  campaign_status?: string;
  leads_synced: number;
  analytics?: Record<string, unknown>;
}

/** Pulls the latest sends, opens, replies and bounces from Instantly. */
export function syncAiSequence(sequenceId: string) {
  return apiFetch<CampaignSync>(`/api/v1/outreach/sync-campaign/${sequenceId}`, { method: "POST" });
}

export interface CampaignReply {
  id?: string;
  subject?: unknown;
  body?: unknown;
  from_email?: string;
  created_at?: string;
  timestamp?: string;
}

/** Replies to the launched campaign, read from Instantly. */
export function aiSequenceReplies(sequenceId: string) {
  return apiFetch<{ replies: CampaignReply[] }>(`/api/v1/outreach/replies/${sequenceId}`);
}

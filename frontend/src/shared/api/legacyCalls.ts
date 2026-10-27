/**
 * Bridge to the classic /api/v1 writes behind calls and touches.
 *
 * Logging a call or a touch keeps the classic server rules: the sequence
 * status moves, dead-end outcomes stop outreach and pull the prospect from
 * Instantly, a booked meeting links to the deal and raises the "create deal?"
 * suggestion, and a cadence task advances its sequence step. Each function goes
 * when its write moves to /api/v2 (docs/rewrite/PLAN.md §7.2).
 */
import { apiFetch } from "./http";

/**
 * The columns a call log writes on the prospect. A PUT made only of these is
 * open to every AE, SDR and admin; anything more is owner-only.
 */
export interface ProspectCallFields {
  call_status: string;
  call_disposition: string;
  call_notes: string | null;
  call_last_at: string;
  next_followup_at?: string;
  /** The prospect status the disposition sets (the server derives the sequence status itself). */
  account_status?: string;
  /** Opened from a sequence step: saving also completes the step and schedules the next. */
  cadence_task_id?: string;
}

export function saveProspectCall(prospectId: string, fields: ProspectCallFields) {
  return apiFetch<unknown>(`/api/v1/contacts/${prospectId}`, { method: "PUT", body: JSON.stringify(fields) });
}

export interface ActivityWrite {
  type: "call" | "email" | "linkedin" | "whatsapp";
  source: "manual";
  content: string;
  contact_id?: string;
  deal_id?: string;
  medium?: string;
  call_outcome?: string;
  event_metadata: Record<string, unknown>;
}

export function createActivity(activity: ActivityWrite) {
  return apiFetch<{ id: string }>("/api/v1/activities/", { method: "POST", body: JSON.stringify(activity) });
}

export interface ReminderWrite {
  contact_id: string;
  company_id?: string;
  note: string;
  due_at: string;
  assigned_to_id?: string;
}

export function createReminder(reminder: ReminderWrite) {
  return apiFetch<unknown>("/api/v1/reminders/", { method: "POST", body: JSON.stringify(reminder) });
}

/** One reminder per prospect, assigned to whoever owns each. */
export function createReminders(prospectIds: string[], note: string, dueAt: string) {
  return apiFetch<{ created: number; requested: number }>("/api/v1/reminders/bulk", {
    method: "POST",
    body: JSON.stringify({ contact_ids: prospectIds, note, due_at: dueAt }),
  });
}

export interface RingResult {
  sent: number;
  removed: number;
  total: number;
  configured: number;
}

/** Push "call this number" to the rep's phone (the Beacon mobile app). */
export function ringMobile(prospectId: string, phone: string) {
  return apiFetch<RingResult>(`/api/v1/push/contacts/${prospectId}/ring-mobile`, { method: "POST", body: JSON.stringify({ phone }) });
}

/** A test ping to the rep's phone, to check notifications arrive before a call block. */
export function sendTestPush() {
  return apiFetch<RingResult>("/api/v1/push/test", { method: "POST" });
}

export interface RecordingUpload {
  audio: Blob;
  prospectId?: string;
  dealId?: string;
  consentAcknowledgedAt: string;
  durationSeconds: number;
}

/** Hands the audio to the transcription worker; poll the recording until it's ready or failed. */
export function uploadRecording({ audio, prospectId, dealId, consentAcknowledgedAt, durationSeconds }: RecordingUpload) {
  const form = new FormData();
  form.append("audio", new File([audio], `call-${Date.now()}.webm`, { type: audio.type || "audio/webm" }));
  if (prospectId) form.append("contact_id", prospectId);
  if (dealId) form.append("deal_id", dealId);
  form.append("consent_acknowledged_at", consentAcknowledgedAt);
  form.append("duration_seconds", String(durationSeconds));
  return apiFetch<{ id: string }>("/api/v1/calls/recordings/", { method: "POST", body: form });
}

/** Fix what Whisper misheard. Only whoever recorded it, or an admin. */
export function editTranscript(recordingId: string, transcript: string) {
  return apiFetch<unknown>(`/api/v1/calls/recordings/${recordingId}`, { method: "PATCH", body: JSON.stringify({ transcript }) });
}

/** Re-runs transcription while the audio is still buffered (about 30 minutes; 410 after). */
export function retryRecording(recordingId: string) {
  return apiFetch<unknown>(`/api/v1/calls/recordings/${recordingId}/retry`, { method: "POST" });
}

/** Hidden from the CRM; the audit log keeps who deleted it. */
export function deleteRecording(recordingId: string) {
  return apiFetch<void>(`/api/v1/calls/recordings/${recordingId}`, { method: "DELETE" });
}

/** A LinkedIn outcome: it can move the sequence status and stop outreach (owner-only, as in the classic app). */
export function saveLinkedInStatus(prospectId: string, status: string, cadenceTaskId?: string) {
  return apiFetch<unknown>(`/api/v1/contacts/${prospectId}`, {
    method: "PUT",
    body: JSON.stringify({
      linkedin_status: status,
      linkedin_last_at: new Date().toISOString(),
      ...(cadenceTaskId ? { cadence_task_id: cadenceTaskId } : {}),
    }),
  });
}

export interface ManualEmailLog {
  status: string;
  last_at: string;
  count: number;
}

/** The manual email log lives in enrichment_data (merged per key on the server), plus the sequence status it moves. */
export function saveEmailLog(prospectId: string, log: ManualEmailLog, sequenceStatus: string | undefined, cadenceTaskId?: string) {
  return apiFetch<unknown>(`/api/v1/contacts/${prospectId}`, {
    method: "PUT",
    body: JSON.stringify({
      enrichment_data: { manual_email: log },
      ...(sequenceStatus ? { sequence_status: sequenceStatus } : {}),
      ...(cadenceTaskId ? { cadence_task_id: cadenceTaskId } : {}),
    }),
  });
}

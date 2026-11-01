/**
 * Bridge to the classic /api/v1 writes behind meetings.
 *
 * The classic server keeps the calendar locks (a manual link survives re-sync),
 * the duplicate check on create, the deal-contact linking and the call-level
 * classifier. Each function goes when its write moves to /api/v2
 * (docs/rewrite/PLAN.md §7.2).
 */
import { apiFetch } from "./http";

export interface MeetingAttendeeWrite {
  name?: string | null;
  email?: string | null;
  title?: string | null;
  contact_id?: string | null;
  role?: string | null;
  matched?: boolean;
  linkedin_url?: string | null;
}

export interface MeetingWrite {
  title: string;
  company_id?: string | null;
  deal_id?: string | null;
  owner_user_id?: string | null;
  scheduled_at?: string | null;
  meeting_type?: string;
  attendees?: MeetingAttendeeWrite[];
}

/** Returns the existing meeting instead when the same one was already logged within two hours. */
export function createMeeting(meeting: MeetingWrite) {
  return apiFetch<{ id: string }>("/api/v1/meetings/", { method: "POST", body: JSON.stringify(meeting) });
}

export interface MeetingChange {
  title?: string;
  company_id?: string | null;
  deal_id?: string | null;
  owner_user_id?: string | null;
  scheduled_at?: string | null;
  /** "scheduled" until something happens; then an outcome value. */
  status?: string;
  meeting_type?: string;
  meeting_url?: string | null;
  attendees?: MeetingAttendeeWrite[];
  raw_notes?: string | null;
  next_steps?: string | null;
  /** True after a rep links or unlinks by hand, so calendar sync leaves the link alone. */
  manually_linked?: boolean;
}

export function updateMeeting(meetingId: string, change: MeetingChange) {
  return apiFetch<unknown>(`/api/v1/meetings/${meetingId}`, { method: "PUT", body: JSON.stringify(change) });
}

export function deleteMeeting(meetingId: string) {
  return apiFetch<void>(`/api/v1/meetings/${meetingId}`, { method: "DELETE" });
}

/** L1/L2/L3 picked by the AE (never overwritten by a re-sync); null hands it back to the classifier. */
export function setCallLevel(meetingId: string, level: string | null) {
  return apiFetch<unknown>(`/api/v1/meetings/${meetingId}/call-level`, { method: "PUT", body: JSON.stringify({ level }) });
}

/** A short-lived signed link to the tl;dv recording, fetched at click time. */
export function recordingUrl(meetingId: string) {
  return apiFetch<{ url?: string | null }>(`/api/v1/meetings/${meetingId}/recording-url`);
}

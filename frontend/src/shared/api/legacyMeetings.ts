/**
 * Bridge to the classic /api/v1 writes behind meetings.
 *
 * The classic server keeps the calendar locks (a manual link survives re-sync),
 * the duplicate check on create, the deal-contact linking, the call-level
 * classifier and the AI pipelines (web intel, briefs, stories, scoring). Each
 * function goes when its write moves to /api/v2 (docs/rewrite/PLAN.md §7.2).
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

/** Web intel: the website, news, Hunter, signals, competitors, attendee intel and an AI briefing. */
export function runIntel(meetingId: string) {
  return apiFetch<Record<string, unknown>>(`/api/v1/meetings/${meetingId}/intelligence`, { method: "POST" });
}

/** What's missing from the account's research, without running anything. */
export function researchGaps(meetingId: string) {
  return apiFetch<{ gaps?: Array<string | { key?: string; label?: string }> } | Array<string | { key?: string; label?: string }>>(
    `/api/v1/meetings/${meetingId}/research-gaps`,
  );
}

/** Fetches only the missing research pieces. */
export function researchMore(meetingId: string) {
  return apiFetch<Record<string, unknown>>(`/api/v1/meetings/${meetingId}/research-more`, { method: "POST" });
}

/** The demo story: opening hook, discovery question, story lineup, differentiation, objections, next step. */
export function writeStory(meetingId: string) {
  return apiFetch<Record<string, unknown>>(`/api/v1/meetings/${meetingId}/demo-strategy`, { method: "POST" });
}

/** The AI pre-meeting brief. */
export function writeBrief(meetingId: string) {
  return apiFetch<{ pre_brief?: string }>(`/api/v1/meetings/${meetingId}/pre-brief`, { method: "POST" });
}

/** Scores the notes and drafts the minutes: score, what went right and wrong, next steps. Saves the notes too. */
export function scoreMeeting(meetingId: string, rawNotes: string) {
  return apiFetch<Record<string, unknown>>(`/api/v1/meetings/${meetingId}/post-score`, { method: "POST", body: JSON.stringify({ raw_notes: rawNotes }) });
}

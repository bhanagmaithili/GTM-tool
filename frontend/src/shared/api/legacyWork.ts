/**
 * Bridge to the classic /api/v1 writes behind tasks, deal documents and email replies.
 *
 * Tasks keep the classic assignment and reminder rules; documents are stored
 * by the classic server (or linked from Drive); replies go out through the
 * rep's own connected Gmail. Each function goes when its write moves to
 * /api/v2 (docs/rewrite/PLAN.md §7.2).
 */
import { apiBlob, apiFetch } from "./http";

export interface TaskWrite {
  entity_type: "contact" | "deal" | "company" | "event";
  entity_id: string;
  title: string;
  description?: string;
  priority?: "low" | "medium" | "high";
  due_at?: string;
  assigned_to_id?: string;
}

export function createTask(task: TaskWrite) {
  return apiFetch<{ id: string }>("/api/v1/tasks/", { method: "POST", body: JSON.stringify(task) });
}

/** Done, dismissed, or back to open. Completing a sequence step's task here does not log its touch. */
export function setTaskStatus(taskId: string, status: "open" | "completed" | "dismissed") {
  return apiFetch<unknown>(`/api/v1/tasks/${taskId}`, { method: "PATCH", body: JSON.stringify({ status }) });
}

export function deleteTask(taskId: string) {
  return apiFetch<void>(`/api/v1/tasks/${taskId}`, { method: "DELETE" });
}

export interface TaskChange {
  title?: string;
  description?: string | null;
  priority?: "low" | "medium" | "high";
  due_at?: string | null;
  assigned_to_id?: string | null;
}

/** Reschedule, reassign, rename or re-prioritise. The assignee, a manual task's creator or an admin. */
export function updateTask(taskId: string, change: TaskChange) {
  return apiFetch<unknown>(`/api/v1/tasks/${taskId}`, { method: "PATCH", body: JSON.stringify(change) });
}

export function addTaskComment(taskId: string, body: string) {
  return apiFetch<unknown>(`/api/v1/tasks/${taskId}/comments`, { method: "POST", body: JSON.stringify({ body }) });
}

/** A suggested task's one-click action (move the stage, re-enrich, convert to a deal…), done by the server. */
export function acceptTask(taskId: string) {
  return apiFetch<unknown>(`/api/v1/tasks/${taskId}/accept`, { method: "POST" });
}

/**
 * Move or clear a prospect's follow-up. It's a call-log field, so any AE, SDR
 * or admin may; the due reminder follows the new time.
 */
export function setFollowUp(prospectId: string, at: string | null) {
  return apiFetch<unknown>(`/api/v1/contacts/${prospectId}`, { method: "PUT", body: JSON.stringify({ next_followup_at: at }) });
}

/** Stored with the deal; 25 MB at most. The same file already on the deal joins its row. */
export function uploadDealDocument(dealId: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<{ id: string }>(`/api/v1/deals/${dealId}/documents`, { method: "POST", body: form });
}

/** Links a Drive file by reference: nothing is copied, and Drive's own sharing applies. */
export function linkDriveDocument(dealId: string, driveFileId: string, filename: string, webViewLink: string) {
  return apiFetch<{ id: string }>(`/api/v1/deals/${dealId}/documents/drive`, {
    method: "POST",
    body: JSON.stringify({ drive_file_id: driveFileId, filename, web_view_link: webViewLink }),
  });
}

/** Archives it: nothing is deleted from a deal, and it can be restored. */
export function archiveDealDocument(dealId: string, documentId: string) {
  return apiFetch<void>(`/api/v1/deals/${dealId}/documents/${documentId}`, { method: "DELETE" });
}

export function restoreDealDocument(dealId: string, documentId: string) {
  return apiFetch<void>(`/api/v1/deals/${dealId}/documents/${documentId}/restore`, { method: "POST" });
}

/** The stored file, fetched with the session so it can be previewed or saved. */
export function downloadDealDocument(dealId: string, documentId: string): Promise<Blob> {
  return apiBlob(`/api/v1/deals/${dealId}/documents/${documentId}/download`);
}

export interface GmailStatus {
  connected: boolean;
  has_send_scope?: boolean;
  email_address?: string | null;
  signature?: string | null;
}

/** Whether your Gmail is connected and allowed to send (no tokens leave the server). */
export function gmailStatus() {
  return apiFetch<GmailStatus>("/api/v1/personal-email-sync/status");
}

/** What goes under everything sent from your main mailbox. */
export function saveMainSignature(signature: string) {
  return apiFetch<{ signature: string | null }>("/api/v1/personal-email-sync/signature", { method: "PUT", body: JSON.stringify({ signature }) });
}

/** A marked test to your own address, from your main mailbox. */
export function sendMainTestMail() {
  return apiFetch<{ to: string; sent_from: string }>("/api/v1/personal-email-sync/test-mail", { method: "POST" });
}

/** Google's consent page for connecting (or re-granting) your Gmail. */
export function gmailConnectUrl() {
  return apiFetch<{ url: string }>("/api/v1/personal-email-sync/connect");
}

export interface EmailSend {
  to: string;
  cc?: string;
  subject: string;
  body: string;
  deal_id?: string;
  contact_id?: string;
  thread_id?: string;
  in_reply_to?: string;
  references?: string;
}

/** Sends from your own Gmail, in the thread when replying, and logs it on the deal. */
export function sendEmail(email: EmailSend) {
  return apiFetch<unknown>("/api/v1/personal-email-sync/send", { method: "POST", body: JSON.stringify(email) });
}

export interface CreatedDocument {
  name: string;
  drive_url: string | null;
  drive_file_id: string | null;
  /** A download link on the CRM, when Drive upload didn't happen. */
  url: string | null;
  summary: string;
}

/** A document Zippy drafted, created in your Drive folder: one of Beacon's templates (mom, nda, proposal, roi, poc_kickoff, poc_deck) or any other doc (doc). */
export function createZippyDocument(request: Record<string, unknown>) {
  return apiFetch<CreatedDocument>("/api/v1/zippy/documents/create", { method: "POST", body: JSON.stringify(request) });
}

/**
 * Connections and syncs on the classic backend: the shared inbox, the report
 * sender, tl;dv and ClickUp (workspace), and each person's Gmail, Google
 * Calendar, Drive folder and Zippy knowledge index (personal).
 */
import { apiFetch } from "./http";

const patch = (body: unknown) => ({ method: "PATCH", body: JSON.stringify(body) });
const post = { method: "POST" };

// ── Shared inbox and report sender (admins) ─────────────────────────────────

export interface SharedInbox {
  configured: boolean;
  inbox?: string;
  connected_email?: string;
  connected_at?: string;
  interval_seconds: number;
  last_sync_epoch?: number | null;
  last_error?: string | null;
}

export const sharedInbox = () => apiFetch<SharedInbox>("/api/v1/settings/email-sync");
export const setSharedInbox = (inbox: string) => apiFetch<SharedInbox>("/api/v1/settings/email-sync", patch({ inbox }));
export const sharedInboxConnectUrl = () => apiFetch<{ url: string }>("/api/v1/settings/email-sync/google/connect-url");
export const disconnectSharedInbox = () => apiFetch<{ status: string }>("/api/v1/settings/email-sync/google", { method: "DELETE" });
export const syncSharedInbox = () => apiFetch<{ status: string; message?: string }>("/api/v1/email-sync/trigger", post);

export interface ReportSender {
  configured: boolean;
  sender_email?: string;
  connected_email?: string;
  connected_at?: string;
  last_error?: string | null;
  has_send_scope: boolean;
}

export const reportSender = () => apiFetch<ReportSender>("/api/v1/settings/report-sender");
export const setReportSender = (sender: string) => apiFetch<ReportSender>("/api/v1/settings/report-sender", patch({ sender_email: sender }));
export const reportSenderConnectUrl = () => apiFetch<{ url: string }>("/api/v1/settings/report-sender/google/connect-url");
export const disconnectReportSender = () => apiFetch<{ status: string }>("/api/v1/settings/report-sender/google", { method: "DELETE" });
/** The shared Zippy calendar that feeds the AEs' daily meeting reminder. */
export const zippyCalendarConnectUrl = () => apiFetch<{ url: string }>("/api/v1/settings/zippy-calendar/google/connect-url");

// ── Sync schedule and sources ───────────────────────────────────────────────

export interface SyncSchedule {
  tldv_sync_enabled: boolean;
  tldv_sync_interval_minutes: number;
  tldv_page_size: number;
  tldv_max_pages: number;
  tldv_last_synced_at?: string | null;
  email_sync_interval_seconds: number;
  deal_health_hour: number;
  /** Track only email CC'd to the zippy+deal alias; bulk inbox sync pauses. */
  zippy_only_email_sync: boolean;
}

export const syncSchedule = () => apiFetch<SyncSchedule>("/api/v1/settings/sync-schedule");
export const setSyncSchedule = (changes: Partial<SyncSchedule>) => apiFetch<SyncSchedule>("/api/v1/settings/sync-schedule", patch(changes));
export const syncTldvNow = () => apiFetch<{ status: string }>("/api/v1/settings/sync-schedule/tldv-now", post);
export const stopTldv = () => apiFetch<{ status: string; tldv_sync_enabled: boolean }>("/api/v1/settings/sync-schedule/tldv-stop", post);

export interface ClickUpSource {
  team_id?: string | null;
  space_id?: string | null;
  deals_list_id?: string | null;
}

export const clickUpSource = () => apiFetch<ClickUpSource>("/api/v1/settings/clickup-crm");
export const setClickUpSource = (source: ClickUpSource) => apiFetch<ClickUpSource>("/api/v1/settings/clickup-crm", patch(source));

// ── Your Gmail, calendar and Drive ──────────────────────────────────────────

export interface PersonalSync {
  connected: boolean;
  email_address?: string;
  last_sync_epoch?: number;
  backfill_completed: boolean;
  last_error?: string;
  has_calendar_scope?: boolean;
  has_drive_scope?: boolean;
  has_send_scope?: boolean;
}

export const personalSync = () => apiFetch<PersonalSync>("/api/v1/personal-email-sync/status");
export const personalConnectUrl = () => apiFetch<{ url: string }>("/api/v1/personal-email-sync/connect");
export const syncPersonalNow = () => apiFetch<{ status: string; email_address: string }>("/api/v1/personal-email-sync/trigger", post);
export const disconnectPersonal = () => apiFetch<{ status: string }>("/api/v1/personal-email-sync/disconnect", post);

export interface DriveFolder {
  id: string;
  name: string;
}

export interface ChosenFolder {
  folder_id?: string;
  folder_name?: string;
  is_admin_folder: boolean;
  owner_email?: string;
}

export const myFolder = () => apiFetch<ChosenFolder>("/api/v1/drive/folder/current");
export const workspaceFolder = () => apiFetch<ChosenFolder>("/api/v1/drive/folder/admin");
export const browseFolders = (parentId?: string) => apiFetch<{ folders: DriveFolder[] }>(`/api/v1/drive/folders${parentId ? `?parent_id=${encodeURIComponent(parentId)}` : ""}`);
export const searchFolders = (query: string) => apiFetch<{ folders: DriveFolder[] }>(`/api/v1/drive/folders/search?q=${encodeURIComponent(query)}`);
export const chooseFolder = (scope: "user" | "admin", folder: DriveFolder) =>
  apiFetch<ChosenFolder>(`/api/v1/drive/folder/${scope === "admin" ? "select-admin" : "select"}`, {
    method: "POST",
    body: JSON.stringify({ folder_id: folder.id, folder_name: folder.name }),
  });
export const clearMyFolder = () => apiFetch<ChosenFolder>("/api/v1/drive/folder/clear", post);

// ── Zippy's knowledge index ─────────────────────────────────────────────────

export interface IndexedFile {
  id: string;
  name: string;
  web_view_link: string;
  qdrant_chunk_count: number;
  last_indexed_at: string | null;
  last_error: string | null;
}

export interface IndexStatus {
  folder_id: string | null;
  folder_name: string | null;
  total_files: number;
  successful: number;
  failed: number;
  skipped?: number;
  total_chunks: number;
  files: IndexedFile[];
  indexing?: boolean;
  last_report?: { files_indexed: number; files_scanned: number; chunks_written: number; files_skipped_unchanged: number; files_failed: number; status?: string } | null;
}

export type Scope = "user" | "admin";

export const indexStatus = (scope: Scope) => apiFetch<IndexStatus>(`/api/v1/knowledge/status?scope=${scope}`);
export const reindex = (scope: Scope, force: boolean) =>
  apiFetch<{ ok: boolean; report: { status?: string } }>(`/api/v1/knowledge/${scope === "admin" ? "reindex-admin" : "reindex"}?force=${force}`, post);
export const resetIndex = (scope: Scope) => apiFetch<{ ok: boolean }>(`/api/v1/knowledge/${scope === "admin" ? "reset-admin" : "reset"}`, post);

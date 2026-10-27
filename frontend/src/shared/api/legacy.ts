/**
 * Bridge to legacy /api/v1 endpoints for actions not yet rebuilt.
 *
 * These carry side effects the rewrite hasn't ported (e.g. parking an account
 * stops its prospects' sequences and removes them from Instantly campaigns),
 * so rebuilt pages call them as-is. Each function is deleted when its module
 * moves to /api/v2 (docs/rewrite/PLAN.md §7.2).
 */
import { apiFetch } from "./http";

/** Leave the reason out (undefined) to keep the one the account has. */
export function setAccountStatus(accountId: string, status: string | null, reason?: string | null) {
  return apiFetch<unknown>(`/api/v1/account-sourcing/companies/${accountId}`, {
    method: "PUT",
    body: JSON.stringify({ account_status: status, ...(reason === undefined ? {} : { account_status_reason: reason }) }),
  });
}

export function assignAccount(accountId: string, role: "ae" | "sdr", userId: string | null) {
  return apiFetch<unknown>(`/api/v1/assignments/company/${accountId}`, {
    method: "PATCH",
    body: JSON.stringify({ role, user_id: userId }),
  });
}

/** Admins only. Carries the classic hand-off rules and sends one summary email per change. */
export function assignAccounts(accountIds: string[], role: "ae" | "sdr", userId: string | null) {
  return apiFetch<unknown>("/api/v1/assignments/bulk-companies", {
    method: "PATCH",
    body: JSON.stringify({ ids: accountIds, role, user_id: userId }),
  });
}

/**
 * A prospect's status. The legacy write path also links a booked meeting to
 * its deal, records disposition history and resets outreach on hand-off.
 */
export function setProspectStatus(prospectId: string, status: string | null, reason: string | null) {
  return apiFetch<unknown>(`/api/v1/account-sourcing/contacts/${prospectId}`, {
    method: "PUT",
    body: JSON.stringify({ account_status: status, account_status_reason: reason }),
  });
}

/** A new SDR starts the prospect's outreach from zero, as on an account hand-off. */
export function assignProspect(prospectId: string, role: "ae" | "sdr", userId: string | null) {
  return apiFetch<unknown>(`/api/v1/assignments/contact/${prospectId}`, {
    method: "PATCH",
    body: JSON.stringify({ role, user_id: userId }),
  });
}

export interface BulkAssignResult {
  updated: number;
  skipped: number;
  /** Accounts whose empty owner slot now follows these prospects. */
  companies_backfilled: number;
}

/** Admins reassign anyone; reps may only claim open slots for themselves or release their own. */
export function assignProspects(prospectIds: string[], role: "ae" | "sdr", userId: string | null) {
  return apiFetch<BulkAssignResult>("/api/v1/assignments/bulk-contacts", {
    method: "PATCH",
    body: JSON.stringify({ ids: prospectIds, role, user_id: userId }),
  });
}

/** A comment on the prospect's timeline; it also nudges a cold account to In progress. */
export function addProspectComment(prospectId: string, body: string) {
  return apiFetch<unknown>("/api/v1/activities/", {
    method: "POST",
    body: JSON.stringify({ type: "comment", source: "manual", content: body, contact_id: prospectId }),
  });
}

export interface SearchHit {
  id: string;
  kind: string;
  title: string;
  subtitle?: string;
  meta?: string;
  link: string;
}

export interface SearchSection {
  key: string;
  label: string;
  items: SearchHit[];
}

/** Accounts, prospects, deals, meetings and more, ranked by the legacy global search. */
export function globalSearch(query: string, signal?: AbortSignal) {
  return apiFetch<{ query: string; sections: SearchSection[] }>(`/api/v1/search/global?q=${encodeURIComponent(query)}`, { signal });
}

/** Open follow-ups for the signed-in user, for the Tasks badge. */
export function openTaskCount() {
  return apiFetch<{ open: number }>("/api/v1/tasks/count");
}

export interface AppNotification {
  id: string;
  type: string;
  title: string;
  body?: string;
  action_payload?: Record<string, unknown>;
  read_at?: string | null;
  dismissed_at?: string | null;
  accepted_at?: string | null;
  created_at: string;
}

export const notifications = {
  list: () => apiFetch<AppNotification[]>("/api/v1/notifications/?limit=30"),
  unreadCount: () => apiFetch<{ unread: number }>("/api/v1/notifications/unread/count"),
  markRead: (id: string) => apiFetch<AppNotification>(`/api/v1/notifications/${id}/read`, { method: "POST" }),
  dismiss: (id: string) => apiFetch<AppNotification>(`/api/v1/notifications/${id}/dismiss`, { method: "POST" }),
  dismissAll: () => apiFetch<{ dismissed: number }>("/api/v1/notifications/dismiss-all", { method: "POST" }),
  accept: (id: string) =>
    apiFetch<{ notification: AppNotification; deal_id?: string }>(`/api/v1/notifications/${id}/accept`, { method: "POST" }),
};

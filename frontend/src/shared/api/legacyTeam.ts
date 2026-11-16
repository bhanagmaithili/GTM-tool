/**
 * Team members and their roles, from the classic /api/v1/auth/users endpoints,
 * and who counts in Sales Analytics (/api/v1/settings/sales-analytics-roster).
 * The server enforces the rules: managers (admins, or roles with Manage team)
 * add and change members; only admins delete; nobody demotes the last admin.
 */
import { apiFetch } from "./http";

export type Role = "ceo" | "superadmin" | "admin" | "sales_head" | "ae" | "sdr" | "marketing_head" | "marketing" | "agency" | "finance";

export interface TeamUser {
  id: string;
  email: string;
  name: string;
  avatar_url: string | null;
  role: Role;
  is_active: boolean;
  /** Off: never suggested for a new account; what they own stays theirs. Admins and the Head of Sales change it. */
  takes_new_accounts: boolean;
  created_at: string;
  updated_at: string;
}

/** Everyone, deactivated members included (managers). */
export function listUsers() {
  return apiFetch<TeamUser[]>("/api/v1/auth/users");
}

/** Active members only (anyone). */
export function listActiveUsers() {
  return apiFetch<TeamUser[]>("/api/v1/auth/users/all");
}

/** Add someone before their first Google sign-in; they sign in with this email. */
export function createUser(data: { email: string; name: string; role: Role }) {
  return apiFetch<TeamUser>("/api/v1/auth/users", { method: "POST", body: JSON.stringify(data) });
}

export function updateUser(userId: string, data: { name?: string; role?: Role; is_active?: boolean; takes_new_accounts?: boolean }) {
  return apiFetch<TeamUser>(`/api/v1/auth/users/${userId}`, { method: "PATCH", body: JSON.stringify(data) });
}

/** Admins: remove someone for good. Refused while records point at them; deactivate instead. */
export function deleteUser(userId: string) {
  return apiFetch<{ status: string; user_id: string }>(`/api/v1/auth/users/${userId}`, { method: "DELETE" });
}

export interface AnalyticsRoster {
  /** Members who count in Sales Analytics beyond AEs and SDRs, who always do. */
  user_ids: string[];
  default_emails: string[];
}

export function analyticsRoster() {
  return apiFetch<AnalyticsRoster>("/api/v1/settings/sales-analytics-roster");
}

export function setAnalyticsRoster(userIds: string[]) {
  return apiFetch<AnalyticsRoster>("/api/v1/settings/sales-analytics-roster", { method: "PATCH", body: JSON.stringify({ user_ids: userIds }) });
}

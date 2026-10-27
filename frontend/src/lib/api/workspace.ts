import type { GlobalSearchResponse, GmailSyncSettings, RolePermissionsSettings, User } from "../../types";
import { BASE, request } from "./core";

// The classic shell's last calls into /api/v1: sign-in, view-as, the cached
// team and settings reads, and the search modal. Each goes when the classic
// shell does (the shell_v2 flag on for everyone).

export const globalSearchApi = {
  search: (query: string) =>
    request<GlobalSearchResponse>(`/api/v1/search/global?q=${encodeURIComponent(query)}`),
};

export const authApi = {
  // Superadmin-only: returns a read-only token + the target user record.
  impersonate: (userId: string) =>
    request<{ token: string; user: User }>("/api/v1/auth/impersonate", {
      method: "POST",
      body: JSON.stringify({ user_id: userId }),
    }),
  googleLoginUrl: () => `${BASE}/api/v1/auth/google/login`,
  listAllUsers: () => request<User[]>("/api/v1/auth/users/all"),
};

export const settingsApi = {
  getRolePermissions: () =>
    request<RolePermissionsSettings>("/api/v1/settings/role-permissions"),
  getGmailSync: () =>
    request<GmailSyncSettings>("/api/v1/settings/email-sync"),
};

// Types for the classic shell's last /api/v1 calls (src/lib/api). Rebuilt code
// uses the generated v2 client in src/shared/api instead.

export interface User {
  id: string;
  email: string;
  name: string;
  avatar_url?: string | null;
  role: "superadmin" | "admin" | "ae" | "sdr" | "marketing" | "agency";
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

// System-generated bell notification. Distinct from Tasks: signals that
// decay on read, not durable work. See app/services/notifications.py.
export type NotificationType =
  | "meeting_booked_suggest_deal"
  | "records_added"
  | "next_step_due"
  | "prospect_followup_due"
  | "marketing_assignment_untouched";

export interface AppNotification {
  id: string;
  user_id: string;
  type: NotificationType | string; // string fallback so unknown future types still render
  title: string;
  body?: string;
  action_payload?: Record<string, unknown>;
  dedup_key?: string;
  read_at?: string;
  dismissed_at?: string;
  accepted_at?: string;
  created_at: string;
  updated_at: string;
}

export interface GlobalSearchItem {
  id: string;
  kind: string;
  title: string;
  subtitle?: string;
  meta?: string;
  link: string;
}

export interface GlobalSearchSection {
  key: string;
  label: string;
  items: GlobalSearchItem[];
}

export interface GlobalSearchResponse {
  query: string;
  sections: GlobalSearchSection[];
}

export interface GmailSyncSettings {
  configured: boolean;
  inbox?: string;
  connected_email?: string;
  connected_at?: string;
  interval_seconds: number;
  last_sync_epoch?: number | null;
  last_error?: string | null;
}

export interface RolePermissionFlags {
  crm_import: boolean;
  prospect_migration: boolean;
  manage_team: boolean;
  run_pre_meeting_intel: boolean;
  manage_reports: boolean;
}

export interface RolePermissionsSettings {
  ae: RolePermissionFlags;
  sdr: RolePermissionFlags;
  marketing: RolePermissionFlags;
  agency: RolePermissionFlags;
}

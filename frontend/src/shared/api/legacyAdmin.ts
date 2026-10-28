/** Admin tools on the classic backend: scheduled-job health, Trash, and the team-wide wipes. */
import { apiFetch } from "./http";

export interface Job {
  beat_name: string;
  task: string;
  schedule: string;
  last_run_at: string | null;
  last_success_at: string | null;
  /** When it last did real work, as opposed to running and skipping. */
  last_effective_at: string | null;
  last_skip_reason: string | null;
  last_status: string | null;
  last_error: string | null;
  last_duration_ms: number | null;
  runs_total: number;
  failures_total: number;
  skips_total: number;
  staleness: "ok" | "idle" | "stale" | "failing" | "unknown";
}

export const jobHealth = () => apiFetch<{ jobs: Job[] }>("/api/v1/admin/job-health");

export interface DeletedAccount {
  id: string;
  name: string;
  domain: string | null;
  deleted_at: string | null;
  merged_into_id: string | null;
  merged_into_name: string | null;
  /** Prospects still attached: what a restore brings back. */
  prospect_count: number;
}

export interface DeletedDeal {
  id: string;
  name: string;
  stage: string | null;
  amount: number | null;
  company_name: string | null;
  deleted_at: string | null;
}

export const deletedAccounts = () => apiFetch<DeletedAccount[]>("/api/v1/companies/trash?limit=200");
export const deletedDeals = () => apiFetch<DeletedDeal[]>("/api/v1/deals/trash?limit=200");
export const restoreAccount = (id: string) =>
  apiFetch<{ id: string; name: string; deals_restored: number; tasks_reopened: number; was_merged_into_id: string | null }>(`/api/v1/companies/${id}/restore`, { method: "POST" });
export const restoreDeal = (id: string) => apiFetch<{ id: string; name: string; tasks_reopened: number }>(`/api/v1/deals/${id}/restore`, { method: "POST" });

/** Permanent: nothing goes to Trash. Superadmins only; the server checks the typed phrase too. */
export const wipe = (scope: "account-sourcing" | "workspace", confirm: string) =>
  apiFetch<{ scope: string; summary: Record<string, number> }>(`/api/v1/account-sourcing/reset/${scope}`, { method: "POST", body: JSON.stringify({ confirm }) });

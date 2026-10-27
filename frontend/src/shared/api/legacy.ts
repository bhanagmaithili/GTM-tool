/**
 * Bridge to legacy /api/v1 endpoints for actions not yet rebuilt.
 *
 * These carry side effects the rewrite hasn't ported (e.g. parking an account
 * stops its prospects' sequences and removes them from Instantly campaigns),
 * so rebuilt pages call them as-is. Each function is deleted when its module
 * moves to /api/v2 (docs/rewrite/PLAN.md §7.2).
 */
import { apiFetch } from "./http";

export function setAccountStatus(accountId: string, status: string | null, reason: string | null) {
  return apiFetch<unknown>(`/api/v1/account-sourcing/companies/${accountId}`, {
    method: "PUT",
    body: JSON.stringify({ account_status: status, account_status_reason: reason }),
  });
}

export function assignAccount(accountId: string, role: "ae" | "sdr", userId: string | null) {
  return apiFetch<unknown>(`/api/v1/assignments/company/${accountId}`, {
    method: "PATCH",
    body: JSON.stringify({ role, user_id: userId }),
  });
}

/**
 * Bridge to the classic /api/v1 marketing writes the rebuilt Marketing Inbound
 * still needs: adding a lead whose company isn't in the CRM yet. The classic server owns
 * their side effects (the marketing alert email, the new account's research).
 * Each function goes when its write moves to /api/v2 (docs/rewrite/PLAN.md §7.2).
 */
import { apiFetch } from "./http";

export interface LeadWithNewAccount {
  account_name: string;
  website: string;
  marketing_channel: string;
  first_name: string;
  last_name: string;
  email?: string | null;
  phone?: string | null;
  title?: string | null;
  linkedin_url?: string | null;
  /** The lead's own AE and SDR. */
  assigned_to_id?: string | null;
  sdr_id?: string | null;
}

/**
 * Admins and the marketing role. Creates the company as a Marketing Inbound account (its research
 * and enrichment start, as for any account added by hand) and the lead on it.
 */
export function addLeadWithNewAccount(lead: LeadWithNewAccount) {
  return apiFetch<{ id: string }>("/api/v1/marketing/prospects/with-account", { method: "POST", body: JSON.stringify(lead) });
}

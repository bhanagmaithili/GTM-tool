/**
 * Bridge to the classic /api/v1 writes that add, import, tag and delete prospects.
 *
 * The classic server dedupes emails, infers the persona and time zone, maps
 * rows to accounts (only admins may create accounts on import) and cleans up
 * a deleted prospect's sequences, tasks and recordings. Each function goes
 * when its write moves to /api/v2 (docs/rewrite/PLAN.md §7.2).
 */
import { apiFetch } from "./http";

export interface NewProspect {
  first_name: string;
  last_name: string;
  email?: string | null;
  phone?: string | null;
  additional_phones?: { number: string; label?: string | null }[];
  title?: string | null;
  linkedin_url?: string | null;
  company_id: string;
  marketing_channel?: string | null;
  /** Marketing leads only: the lead's own AE and SDR, honoured for admins and the marketing role. Left out, the lead
   *  takes the account's marketing owners (a shared account's marketing pair). */
  assigned_to_id?: string | null;
  sdr_id?: string | null;
}

/**
 * 409 when the email already belongs to a prospect. Marketing leads (admins and the marketing role) need a channel;
 * one added to a regular account marks only the lead, and the account joins Marketing Inbound as a shared account.
 */
export function createProspect(prospect: NewProspect, origin?: "marketing") {
  return apiFetch<{ id: string }>(`/api/v1/contacts/${origin ? `?origin=${origin}` : ""}`, { method: "POST", body: JSON.stringify(prospect) });
}

/** Hard delete; deals and activity history stay, sequences, tasks, reminders and recordings go. */
export function deleteProspect(prospectId: string) {
  return apiFetch<void>(`/api/v1/contacts/${prospectId}`, { method: "DELETE" });
}

export function deleteProspects(prospectIds: string[]) {
  return apiFetch<{ deleted: number; requested: number; skipped_not_owned: number }>("/api/v1/contacts/bulk-delete", {
    method: "POST",
    body: JSON.stringify({ ids: prospectIds }),
  });
}

export interface ImportedAccount {
  name?: string | null;
  domain?: string | null;
  prospect_count?: number;
  company_name?: string | null;
}

export interface ProspectImport {
  imported_rows: number;
  created_count: number;
  updated_count: number;
  skipped_count: number;
  warning_count: number;
  missing_company_count: number;
  missing_companies: ImportedAccount[];
  created_company_count: number;
  created_companies: ImportedAccount[];
  existing_company_count: number;
  existing_companies: ImportedAccount[];
  conflict_count: number;
  conflict_details: string[];
  events_tagged_count: number;
  message: string;
}

/** A .csv or .xlsx of prospects. Only admins may create the missing accounts. */
export function importProspects(file: File, createAccounts: boolean, origin?: "marketing") {
  const form = new FormData();
  form.append("file", file);
  form.append("auto_create_companies", String(createAccounts));
  return apiFetch<ProspectImport>(`/api/v1/contacts/import-csv${origin ? `?origin=${origin}` : ""}`, { method: "POST", body: form });
}

/** Tags the prospects (and their accounts) with an event, as the Marketing team reports on them. */
export function tagEvent(event: string, prospectIds: string[]) {
  return apiFetch<{ contacts_changed: number; companies_changed: number }>("/api/v1/events/tag", {
    method: "POST",
    body: JSON.stringify({ event, contact_ids: prospectIds, company_ids: [], action: "add", include_companies: true }),
  });
}

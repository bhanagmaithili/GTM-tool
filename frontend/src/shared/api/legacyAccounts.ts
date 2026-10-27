/**
 * Bridge to the classic /api/v1 account endpoints the rebuilt Accounts pages
 * still need: imports (upload, progress, the TAL review), adding accounts by
 * hand, domains and merges, the data-health queue, Recotap, events, notes,
 * research, the AI sales brief, Instantly, deletes and bulk owner changes from a file. Imports are
 * listed here too, because the classic server works out their progress, ETA
 * and verdict counts. Each function goes when its endpoint moves to /api/v2
 * (docs/rewrite/PLAN.md §7.2).
 */
import type { AccountBrief } from "./generated/model";
import { apiBlob, apiFetch } from "./http";

type Origin = "marketing" | undefined;
const withOrigin = (origin: Origin) => (origin ? `origin=${origin}` : "");

/** The classic API writes UTC times without a zone; mark them, or browsers read them as local time. */
export function utc<T extends string | null | undefined>(value: T): T {
  return (typeof value === "string" && /T\d{2}:\d{2}/.test(value) && !/(Z|[+-]\d{2}:?\d{2})$/.test(value) ? `${value}Z` : value) as T;
}

export interface ImportBatch {
  id: string;
  filename: string;
  /** pending, processing, awaiting_confirmation, completed, failed or cancelled. */
  status: string;
  total_rows: number;
  processed_rows: number;
  created_companies: number;
  skipped_rows: number;
  failed_rows: number;
  created_by_name: string | null;
  error_log: unknown;
  current_stage: string | null;
  progress_message: string | null;
  eta_seconds: number | null;
  contacts_found: number | null;
  verdict_summary: { target?: number; watch?: number; non_target?: number; unknown?: number; message?: string } | null;
  requires_confirmation: boolean;
  /** For an account added by hand: the account it created or reused. */
  meta?: { company_id?: string; company_name?: string } | null;
  created_at: string;
  updated_at: string;
}

const inUtc = (batch: ImportBatch): ImportBatch => ({ ...batch, created_at: utc(batch.created_at), updated_at: utc(batch.updated_at) });

/**
 * A CSV or XLSX of target companies. The server skips accounts it already has,
 * then researches the new ones with Apollo, Hunter and Claude (credits), unless
 * the file's TAL verdicts need a go-ahead first.
 */
export function uploadAccounts(file: File, origin?: Origin) {
  const body = new FormData();
  body.append("file", file);
  return apiFetch<ImportBatch>(`/api/v1/account-sourcing/upload?${withOrigin(origin)}`, { method: "POST", body }).then(inUtc);
}

export function listImports(origin?: Origin, limit = 30) {
  return apiFetch<ImportBatch[]>(`/api/v1/account-sourcing/batches?limit=${limit}&${withOrigin(origin)}`).then((batches) => batches.map(inUtc));
}

/** Research the whole import although some rows aren't Target verdicts (spends credits). */
export function confirmImport(batchId: string) {
  return apiFetch<ImportBatch>(`/api/v1/account-sourcing/batches/${batchId}/confirm`, { method: "POST", body: JSON.stringify({ force: true }) }).then(inUtc);
}

/** Keep the imported accounts without researching them. */
export function cancelImport(batchId: string) {
  return apiFetch<ImportBatch>(`/api/v1/account-sourcing/batches/${batchId}/cancel`, { method: "POST" }).then(inUtc);
}

export interface ManualAccount {
  name: string;
  domain?: string | null;
  assigned_to_id?: string | null;
  sdr_id?: string | null;
  /** Required for Marketing Inbound accounts: "events:<name>" or "other:<text>". */
  marketing_channel?: string | null;
}

/** One account, researched like an import row (Apollo, Hunter and Claude credits). */
export function addAccount(account: ManualAccount, origin?: Origin) {
  return apiFetch<ImportBatch>(`/api/v1/account-sourcing/companies/manual?${withOrigin(origin)}`, { method: "POST", body: JSON.stringify(account) }).then(inUtc);
}

/** Moves everything of `sourceId` onto `survivorId`; the source's domains become aliases and it is soft-deleted. */
export function mergeAccounts(survivorId: string, sourceId: string) {
  return apiFetch<unknown>(`/api/v1/account-sourcing/companies/${survivorId}/merge`, { method: "POST", body: JSON.stringify({ source_company_id: sourceId }) });
}

/** Domains live on the classic record, which re-matches prospects when they change. Aliases are replaced wholesale. */
export function updateDomains(accountId: string, change: { domain?: string; additional_domains?: string[] }) {
  return apiFetch<unknown>(`/api/v1/account-sourcing/companies/${accountId}`, { method: "PUT", body: JSON.stringify(change) });
}

/** Soft delete: the account leaves every list, its history stays, and an admin can restore it. */
export function deleteAccount(accountId: string) {
  return apiFetch<void>(`/api/v1/companies/${accountId}`, { method: "DELETE" });
}

export interface Tombstone {
  deleted: boolean;
  name?: string | null;
  deleted_at?: string | null;
  merged_into_id?: string | null;
  merged_into_name?: string | null;
}

/** Why an account link dead-ends: deleted, or merged into which account. */
export function accountTombstone(accountId: string) {
  return apiFetch<Tombstone>(`/api/v1/companies/${accountId}/tombstone`).then((t) => ({ ...t, deleted_at: utc(t.deleted_at) }));
}

/** Every sourced prospect, or one import's. */
export function exportProspectsCsv(batchId?: string) {
  return apiBlob(`/api/v1/account-sourcing/export-contacts${batchId ? `?batch_id=${batchId}` : ""}`);
}

/** One import's accounts with the file's own columns. */
export function exportImportCsv(batchId: string) {
  return apiBlob(`/api/v1/account-sourcing/export?batch_id=${batchId}`);
}

/** Research from the web and the account's own prospects with Claude: no Apollo or Hunter credits. Fills the account brief. */
export function researchAccount(accountId: string) {
  return apiFetch<{ task_id: string }>(`/api/v1/account-sourcing/companies/${accountId}/icp-research?free=true`, { method: "POST" });
}

/** Fetch the latest Google News items about the account (free). */
export function refreshNews(accountId: string) {
  return apiFetch<{ signals_created: number }>(`/api/v1/signals/company/${accountId}/refresh`, { method: "POST" });
}

export function addAccountNote(accountId: string, body: string) {
  return apiFetch<unknown>(`/api/v1/account-sourcing/companies/${accountId}/notes`, { method: "POST", body: JSON.stringify({ body }) });
}

/** Add or remove an event tag on accounts. */
export function tagAccounts(event: string, accountIds: string[], action: "add" | "remove" = "add") {
  return apiFetch<{ event: string; companies_changed: number }>("/api/v1/events/tag", {
    method: "POST",
    body: JSON.stringify({ event, company_ids: accountIds, contact_ids: [], action }),
  });
}

export interface CampaignLaunch {
  pushed: number;
  failed: number;
  skipped_terminal?: number;
  instantly_campaign_id: string;
}

/** One Instantly campaign for every prospect on the account with a drafted sequence; the emails start sending. */
/** Writes the sales brief with AI (one Claude call) and keeps it on the account, so the team reads it without paying again. */
export function writeAccountBrief(accountId: string) {
  return apiFetch<AccountBrief>(`/api/v1/intelligence/${accountId}/brief`, { method: "POST" });
}

export function launchAccountCampaign(accountId: string, sendingAccount: string, campaignName?: string) {
  return apiFetch<CampaignLaunch>(`/api/v1/outreach/launch-company/${accountId}`, {
    method: "POST",
    body: JSON.stringify({ sending_account: sendingAccount, campaign_name: campaignName || null }),
  });
}

export interface SdrConflict {
  company_id: string;
  company_name: string;
  company_sdr_id: string;
  company_sdr_name: string | null;
  contact_sdr_id: string;
  contact_sdr_name: string | null;
  prospect_count: number;
}

export interface Misattached {
  contact_id: string;
  contact_name: string;
  contact_email: string | null;
  contact_domain: string | null;
  current_company_id: string;
  current_company_name: string | null;
  current_company_domain: string | null;
  suggested_company_id: string | null;
  suggested_company_name: string | null;
  domain_owner_id: string | null;
  domain_owner_name: string | null;
  /** alias_gap: the account is missing a domain; misattached: another account owns it. */
  likely_cause: "alias_gap" | "misattached";
  evidence: string;
}

export interface DomainCorrection {
  company_id: string;
  company_name: string;
  current_domain: string;
  suggested_domain: string;
  evidence_count: number;
  suggested_domain_taken: boolean;
}

export interface HealthReport {
  generated_at: string;
  sdr_conflicts: { total: number; rows: SdrConflict[] };
  misattached: { total: number; alias_gap_total: number; misattached_total: number; rows: Misattached[] };
  domain_corrections: { total: number; rows: DomainCorrection[] };
}

/** Read-only data-quality report (admins); each fix goes through the ordinary write endpoints. */
export function healthReport(limit = 200) {
  return apiFetch<HealthReport>(`/api/v1/account-sourcing/data-health?limit=${limit}`).then((report) => ({ ...report, generated_at: utc(report.generated_at) }));
}

/** Pull Recotap's latest intent scores and journey stages (admins). */
export function syncRecotap() {
  return apiFetch<Record<string, unknown>>("/api/v1/account-sourcing/recotap/refresh", { method: "POST" });
}

export interface ReassignRow {
  row_number: number;
  identifier: string;
  /** ok (will change), no_change, not_found, ambiguous, unknown_rep or no_identifier. */
  status: string;
  message: string;
  company_id: string | null;
  company_name: string | null;
  current_ae: string | null;
  current_sdr: string | null;
  new_ae: string | null;
  new_sdr: string | null;
}

export interface ReassignResult {
  dry_run: boolean;
  filename: string;
  summary: Record<string, number>;
  rows: ReassignRow[];
  applied: { ae_changed: number; sdr_changed: number; contacts_touched: number } | null;
}

/** A sheet of account (or domain), AE and SDR columns: a dry run previews, the real run applies the same file. */
export function reassignFromFile(file: File, dryRun: boolean) {
  const body = new FormData();
  body.append("file", file);
  return apiFetch<ReassignResult>(`/api/v1/assignments/bulk-upload?dry_run=${dryRun}`, { method: "POST", body });
}

/** Moves a prospect to another account (fixing a misattached one). */
export function moveProspect(prospectId: string, accountId: string) {
  return apiFetch<unknown>(`/api/v1/contacts/${prospectId}`, { method: "PUT", body: JSON.stringify({ company_id: accountId }) });
}

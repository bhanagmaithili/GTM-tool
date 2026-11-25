import { apiFetch } from "@/shared/api/http";

/** The account import's endpoints (POST /api/v2/sourcing/import/preview and /api/v2/sourcing/import). Swap for the generated hooks after the next client regeneration. */
export type ImportOutcome = "new" | "near_duplicate" | "returning" | "existing" | "already_queued" | "invalid_domain" | "free_mail" | "duplicate_in_list" | "empty";
export interface SourcingImportLine {
  row: number;
  company: string;
  domain: string;
  outcome: ImportOutcome;
  note?: string | null;
  matched_name?: string | null;
  /** The AE and SDR the row will go to by name, empty when none was given or the one given can't be used (the note says why). */
  ae?: string;
  sdr?: string;
}
export interface SourcingImportPreview {
  rows: number;
  will_import: number;
  new: number;
  near_duplicates: number;
  returning: number;
  existing: number;
  already_queued: number;
  invalid: number;
  free_mail: number;
  duplicates_in_list: number;
  empty: number;
  queue: string;
  /** Rows that will go in with an AE or an SDR from the file. */
  with_owners?: number;
  lines: SourcingImportLine[];
}
export interface SourcingImportDone {
  imported: number;
  skipped: number;
  queue: string;
}
export interface ImportBody {
  section: "sales" | "partner";
  text: string;
  filename?: string;
  expected?: number;
}

const post = <T,>(url: string, body: ImportBody) => apiFetch<T>(url, { method: "POST", body: JSON.stringify(body) });
export const previewAccountImport = (body: ImportBody) => post<SourcingImportPreview>("/api/v2/sourcing/import/preview", body);
export const importSourcingAccounts = (body: ImportBody) => post<SourcingImportDone>("/api/v2/sourcing/import", body);

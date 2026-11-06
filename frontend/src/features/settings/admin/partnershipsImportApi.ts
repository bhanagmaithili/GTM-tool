import { apiBlob, apiFetch } from "@/shared/api/http";

/** The Partnerships migration dry run (spec 46.17): the response of POST /api/v2/migration/partnerships/dry-run. */
export interface ImportIssue {
  row: number;
  kind: "error" | "unmatched";
  message: string;
}
export interface ImportTab {
  tab: string;
  found: boolean;
  rows: number;
  create: number;
  update: number;
  skipped: number;
  issues: ImportIssue[];
}
export interface ImportDryRun {
  ready: boolean;
  tabs: ImportTab[];
  new_tags: Record<string, string[]>;
  errors: number;
  unmatched: number;
}

export function dryRunPartnershipsImport(file: File): Promise<ImportDryRun> {
  const body = new FormData();
  body.append("file", file);
  return apiFetch<ImportDryRun>("/api/v2/migration/partnerships/dry-run", { method: "POST", body });
}

export const partnershipsTemplate = () => apiBlob("/api/v2/migration/partnerships/template");

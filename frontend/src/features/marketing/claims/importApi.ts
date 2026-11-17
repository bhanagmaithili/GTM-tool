import { useMutation, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import { claimsKey } from "./claimsApi";

/** The claims CSV import (gtm/modules/competitor_claims/importer.py), hand-typed because it is a file upload. */
export type ImportAction = "create" | "skip_exists" | "skip_duplicate" | "invalid";
export interface ImportRow {
  line: number;
  external_id: string | null;
  competitor: string;
  claim: string;
  action: ImportAction;
  reason: string | null;
  warning: string | null;
}
export interface ImportResult {
  file_sha: string;
  applied: boolean;
  total: number;
  create: number;
  skip_exists: number;
  skip_duplicate: number;
  invalid: number;
  rows: ImportRow[];
}

const URL = "/api/v2/competitor-claims/import";

const send = (path: "dry-run" | "apply", file: File, sha?: string) => {
  const body = new FormData();
  body.append("file", file);
  if (sha) body.append("confirm_sha", sha);
  return apiFetch<ImportResult>(`${URL}/${path}`, { method: "POST", body });
};

export const useCheckClaimsImport = () => useMutation({ mutationFn: (file: File) => send("dry-run", file) });

export function useApplyClaimsImport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ file, sha }: { file: File; sha: string }) => send("apply", file, sha),
    onSuccess: () => void client.invalidateQueries({ queryKey: claimsKey }),
  });
}

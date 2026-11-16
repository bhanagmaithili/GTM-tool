import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The ads export routes (gtm/modules/marketing_ads/api.py), hand-typed until the generated client is regenerated. */
export interface CurrencyTotals {
  spend: string;
  impressions: number;
  clicks: number;
  conversions: number;
}
export interface BadRow {
  line: number;
  reason: string;
  raw?: string;
}
export interface AdExportTotals {
  by_currency?: Record<string, CurrencyTotals>;
  rows?: number;
  bad_rows?: number;
  errors?: BadRow[];
}
export interface AdExportSummary {
  id: string;
  platform: "linkedin" | "reddit";
  period_from: string | null;
  period_to: string | null;
  file_name: string;
  status: string;
  totals: AdExportTotals;
  created_at: string;
  has_review: boolean;
}
export interface AdExport extends AdExportSummary {
  review: Record<string, unknown> | null;
}
export interface AdExportUploaded {
  export: AdExport;
  review_started: boolean;
  message: string;
}

const URL = "/api/v2/marketing/ads-exports";
const KEY = ["marketing", "ads-exports"] as const;

export const useAdExports = () => useQuery({ queryKey: KEY, queryFn: () => apiFetch<AdExportSummary[]>(URL), retry: false, staleTime: 30_000 });

export const useAdExport = (id: string | null) => useQuery({ queryKey: [...KEY, id], queryFn: () => apiFetch<AdExport>(`${URL}/${id}`), enabled: Boolean(id) });

export function useUploadAdExport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => {
      const body = new FormData();
      body.append("file", file);
      return apiFetch<AdExportUploaded>(URL, { method: "POST", body });
    },
    onSuccess: () => void client.invalidateQueries({ queryKey: KEY }),
  });
}

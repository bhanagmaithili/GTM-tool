import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The asset metrics routes (gtm/modules/marketing_assets/metrics_api.py), hand-typed until the generated client is regenerated. */
export interface UnmatchedRow {
  line: number;
  url: string | null;
  reason: string;
  kind: "unmatched" | "bad";
}
export interface MetricUploadResult {
  id: string | null;
  source: string;
  file_name: string;
  rows_total: number;
  matched: number;
  unmatched: UnmatchedRow[];
  weeks: string[];
  metrics_written: number;
  preview: boolean;
}
export interface SummaryMetric {
  source: string;
  metric: string;
  value: string | number;
}
export interface AssetSummary {
  asset_id: string;
  asset_key: string;
  title: string;
  metrics: SummaryMetric[];
}
export interface MetricsSummary {
  weeks: string[];
  assets: AssetSummary[];
  authors: { author_id: string; metrics: SummaryMetric[] }[];
}
export interface AssetChoice {
  id: string;
  title: string;
}

const BASE = "/api/v2/marketing/assets";
const KEY = ["marketing", "asset-metrics"] as const;

export const useMetricsSummary = (weeks = 8) =>
  useQuery({ queryKey: [...KEY, "summary", weeks], queryFn: () => apiFetch<MetricsSummary>(`${BASE}/metrics/summary?weeks=${weeks}`), retry: false, staleTime: 30_000 });

export const useAssetChoices = () =>
  useQuery({ queryKey: [...KEY, "assets"], queryFn: async () => (await apiFetch<{ items: AssetChoice[] }>(BASE)).items, retry: false, staleTime: 30_000 });

export interface UploadArgs {
  file: File;
  source?: string;
  weekStart?: string;
  preview: boolean;
}

export function useUploadMetrics() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ file, source, weekStart, preview }: UploadArgs) => {
      const body = new FormData();
      body.append("file", file);
      if (source) body.append("source", source);
      if (weekStart) body.append("week_start", weekStart);
      body.append("preview", preview ? "true" : "false");
      return apiFetch<MetricUploadResult>(`${BASE}/metrics/upload`, { method: "POST", body });
    },
    onSuccess: (done) => {
      if (!done.preview) void client.invalidateQueries({ queryKey: KEY });
    },
  });
}

export function useWriteMetrics(assetId: string) {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: KEY });
  return {
    weekly: useMutation({
      mutationFn: (args: { weekStart: string; metric: string; value: string }) =>
        apiFetch(`${BASE}/${assetId}/metrics`, { method: "POST", body: JSON.stringify({ week_start: args.weekStart, metrics: [{ metric: args.metric, value: args.value }] }) }),
      onSuccess: done,
    }),
    inbound: useMutation({
      mutationFn: (args: { count: number; note: string }) => apiFetch(`${BASE}/${assetId}/inbound-messages`, { method: "POST", body: JSON.stringify({ count: args.count, note: args.note || null }) }),
      onSuccess: done,
    }),
  };
}

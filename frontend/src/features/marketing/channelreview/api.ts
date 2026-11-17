import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

// TODO(Build): hand-typed (gtm/modules/marketing_review/api.py) until the generated client is regenerated; then import these from the generated model.
export type Tab = "weekly" | "monthly";
export type Which = "this" | "last";

export interface MarketingReviewUnavailable { available: false; why: string }
export interface TileResult { label: string; value: number | null; target: number | null; as_of: string | null; source: string | null; percent: number | null }
export interface FindingLine { id: string; title: string; severity: string; first_seen_at: string; flagged: boolean }
export interface PostedPiece { id: string; title: string; kind: string; posted_at: string; url: string | null }
export interface BacklogCounts { accepted: number; rejected: number; running_low: boolean; available?: undefined }
export interface SuggestionCounts { suggested: number; accepted: number; available?: undefined }
export interface ChannelReview {
  channel_id: string; name: string; motion: string; state: string; result_so_far: string | null; result_as_of: string | null;
  tiles: TileResult[]; findings: FindingLine[]; posted: PostedPiece[]; overdue_tasks: number;
  backlog: BacklogCounts | MarketingReviewUnavailable; suggestions: SuggestionCounts | MarketingReviewUnavailable;
}
export interface Person { id: string; name: string }
export interface OwnerReview { owner: Person | null; channels: ChannelReview[] }
export interface MarketingReviewItem { id: string; channel: string | null; owner_user_id: string | null; owner_name: string | null; text: string; due_on: string | null; has_task: boolean }
export interface MarketingReviewAnswer {
  period: Tab; window_start: string; window_end: string; label: string; owners: OwnerReview[];
  session_id: string | null; notes: string; items: MarketingReviewItem[]; can_edit: boolean;
}
export interface MarketingPastReview { session_id: string; period: Tab; period_start: string; items: number; has_notes: boolean }

const base = "/api/v2/marketing/review";

export const useChannelReview = (tab: Tab, which: Which) =>
  useQuery({ queryKey: [base, tab, which], queryFn: () => apiFetch<MarketingReviewAnswer>(`${base}/${tab}?which=${which}`) });

export const usePastChannelReviews = () => useQuery({ queryKey: [base, "past"], queryFn: () => apiFetch<MarketingPastReview[]>(`${base}/past`) });

export function useSaveNotes(tab: Tab, which: Which) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (notes: string) => apiFetch<{ saved: boolean }>(`${base}/${tab}/notes?which=${which}`, { method: "PUT", body: JSON.stringify({ notes }), headers: { "content-type": "application/json" } }),
    onSuccess: () => void client.invalidateQueries({ queryKey: [base] }),
  });
}

export function useAddItem(tab: Tab, which: Which) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { text: string; channel?: string | null; owner_user_id?: string | null }) =>
      apiFetch<MarketingReviewItem>(`${base}/${tab}/items?which=${which}`, { method: "POST", body: JSON.stringify(body), headers: { "content-type": "application/json" } }),
    onSuccess: () => void client.invalidateQueries({ queryKey: [base] }),
  });
}

export interface MarketingReviewStarted { made: number; already_running: number; owners: number; skipped_no_owner: number }

/** Start the Friday weekly and monthly review tasks for each channel owner; only when pressed, one open task per owner and rhythm. */
export function useStartReviews() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<MarketingReviewStarted>(`${base}/start`, { method: "POST" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["tasks"] }),
  });
}

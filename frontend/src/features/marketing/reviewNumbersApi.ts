import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The review-site numbers routes (gtm/modules/marketing_plan/review_numbers_api.py), hand-typed until the generated client is regenerated. */
export interface ReviewCell {
  site: string;
  field: "count" | "rating" | "new";
  label: string;
  value: number | null;
  source: string | null;
  locked: boolean;
  entered_by: string | null;
}
export interface ReviewSite {
  site: string;
  name: string;
  cells: ReviewCell[];
}
export interface ReviewNumbers {
  month: string;
  sites: ReviewSite[];
}
export interface ReviewEntry {
  site: string;
  field: string;
  value: number;
}
export interface ReviewSaveResult {
  saved: number;
  skipped_synced: string[];
  numbers: ReviewNumbers;
}

const KEY = ["marketing", "review-numbers"] as const;
const URL = "/api/v2/marketing/control/review-numbers";

export const useReviewNumbers = (month: string) =>
  useQuery({ queryKey: [...KEY, month], queryFn: () => apiFetch<ReviewNumbers>(`${URL}?month=${month}`), retry: false, staleTime: 30_000 });

export function useSaveReviewNumbers() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (args: { month: string; entries: ReviewEntry[] }) => apiFetch<ReviewSaveResult>(URL, { method: "PUT", body: JSON.stringify(args) }),
    onSuccess: () => void client.invalidateQueries({ queryKey: KEY }),
  });
}

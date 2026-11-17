import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The Excluded companies routes (gtm/modules/accounts/excluded_api.py), hand-typed until the generated client is regenerated. */
export interface ExcludedView {
  id: string;
  domain: string;
  name: string;
  code: string;
  code_label: string;
  reason: string | null;
  company_id: string | null;
  in_crm: boolean;
  people_open: number;
  added_by: string | null;
  added_at: string;
  removed_at: string | null;
  removed_by: string | null;
}
export interface ExcludedList {
  live: ExcludedView[];
  history: ExcludedView[];
}
export interface ExcludedIn {
  domain: string;
  code: string;
  reason?: string | null;
  name?: string | null;
}
export interface ExcludedAdded {
  added: string[];
  skipped: string[];
}

export const CODES: { value: string; label: string }[] = [
  { value: "competitor", label: "Competitor" },
  { value: "partner_led", label: "Partner-led" },
  { value: "other", label: "Other" },
];

const KEY = ["settings", "excluded-companies"] as const;
const URL = "/api/v2/excluded-companies";

export const useExcluded = () =>
  useQuery({
    queryKey: KEY,
    queryFn: () => apiFetch<ExcludedList>(URL),
    retry: false,
    staleTime: 30_000,
  });

export function useAddExcluded() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (items: ExcludedIn[]) =>
      apiFetch<ExcludedAdded>(URL, {
        method: "POST",
        body: JSON.stringify({ items }),
      }),
    onSuccess: () => void client.invalidateQueries({ queryKey: KEY }),
  });
}

export function useRemoveExcluded() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      apiFetch<{ people_restored: number }>(`${URL}/${id}`, {
        method: "DELETE",
      }),
    onSuccess: () => void client.invalidateQueries({ queryKey: KEY }),
  });
}

/** The domains in a pasted text: one per line or separated by commas or spaces. */
export const domainsOf = (text: string): string[] => [
  ...new Set(
    text
      .split(/[\s,;]+/)
      .map((word) => word.trim())
      .filter(Boolean),
  ),
];

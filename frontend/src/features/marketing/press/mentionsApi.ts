import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The monthly mentions routes (gtm/modules/press_targets/mentions_api.py), hand-typed until the generated client is regenerated. */
export interface TargetRef {
  id: string;
  name: string;
  outlet: string;
}
export interface ListedMention {
  id: string;
  month: string;
  outlet: string;
  url: string;
  author: string | null;
  target: TargetRef | null;
  suggested: TargetRef[];
}
export interface MentionCount {
  kind: "analyst" | "press";
  label: string;
  value: number | null;
  source: string | null;
  locked: boolean;
  entered_by: string | null;
}
export interface MonthlyMentions {
  month: string;
  counts: MentionCount[];
  note: string | null;
  listed: ListedMention[];
}
export interface MentionRowInput {
  outlet: string;
  url: string;
  author?: string | null;
}
export interface MentionsInput {
  month: string;
  analyst: number;
  press: number;
  note?: string | null;
  mentions: MentionRowInput[];
}
export interface MentionsSaveResult {
  saved: number;
  skipped_synced: string[];
  listed_added: number;
  listed_skipped: number;
  mentions: MonthlyMentions;
}

const KEY = ["marketing", "press-mentions"] as const;
const URL = "/api/v2/press-targets/mentions";

export const useMonthlyMentions = (month: string) =>
  useQuery({ queryKey: [...KEY, month], queryFn: () => apiFetch<MonthlyMentions>(`${URL}?month=${month}`), retry: false, staleTime: 30_000 });

export const useTargetMentions = (targetId: string) =>
  useQuery({ queryKey: [...KEY, "target", targetId], queryFn: () => apiFetch<ListedMention[]>(`/api/v2/press-targets/${targetId}/mentions`), retry: false });

export function useSaveMentions() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: MentionsInput) => apiFetch<MentionsSaveResult>(URL, { method: "PUT", body: JSON.stringify(body) }),
    onSuccess: () => void client.invalidateQueries({ queryKey: KEY }),
  });
}

export function useLinkMention() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (args: { id: string; targetId: string | null }) => apiFetch<ListedMention>(`${URL}/${args.id}/target`, { method: "PUT", body: JSON.stringify({ target_id: args.targetId }) }),
    onSuccess: () => void client.invalidateQueries({ queryKey: KEY }),
  });
}

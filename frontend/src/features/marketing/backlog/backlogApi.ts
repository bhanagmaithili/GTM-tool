import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import { useAuth } from "@/shared/session/auth";

/** The Marketing backlog API (gtm/modules/marketing_backlog), hand-typed until the generated client is regenerated. */
export type BacklogStatus = "suggested" | "accepted" | "scheduled" | "done" | "rejected";
export interface Person {
  id: string;
  name: string;
}
export interface Counters {
  suggested: number;
  accepted: number;
  scheduled: number;
  done: number;
  rejected: number;
  ever_accepted: number;
  ever_rejected: number;
  accept_rate: number | null;
}
export interface BacklogChannel {
  id: string;
  name: string;
  motion_name: string;
  owner: Person | null;
  owner_note: string | null;
  can_manage: boolean;
  counters: Counters;
  /** Added by the Backlog redesign (P1); the page falls back to the counters while the API does not send them. */
  parked?: boolean;
  cadence?: string | null;
  is_mine?: boolean;
  running?: boolean;
  to_review?: number;
  up_next?: number;
  next_run?: NextRun | null;
}
export interface NextRun {
  sequence_name?: string | null;
  needs_theme_by?: string | null;
  takes_item_id?: string | null;
}
export interface Evidence {
  source?: string | null;
  ref?: string | null;
  excerpt?: string | null;
}
export interface BacklogItem {
  id: string;
  channel_id: string;
  channel_name: string;
  kind: string;
  title: string;
  why_now: string | null;
  evidence: Evidence[];
  target_phrase: string | null;
  audience: string | null;
  angle: string | null;
  suggested_format: string | null;
  priority: number | null;
  status: BacklogStatus;
  source: "agent" | "person";
  source_label: string;
  reject_reason: string | null;
  awaiting_approval: boolean;
  can_manage: boolean;
  can_approve: boolean;
  piece_id: string | null;
  created_at: string;
  updated_at: string;
}
export interface BacklogEvent {
  kind: string;
  by: Person | null;
  body: string | null;
  created_at: string;
}
export interface BacklogItemDetail extends BacklogItem {
  events: BacklogEvent[];
}
export interface ItemFields {
  title: string;
  why_now?: string | null;
  target_phrase?: string | null;
  audience?: string | null;
  angle?: string | null;
  suggested_format?: string | null;
}

const BASE = "/api/v2/marketing-backlog";
const KEY = [BASE];
const json = (method: string, body?: unknown): RequestInit => ({ method, headers: { "Content-Type": "application/json" }, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });

/** Who is looking: the effective user (the person being viewed under view-as). Answers that depend on the viewer are keyed by it, so switching view-as never shows the last person's answer. */
const useViewer = () => useAuth().user?.id ?? "anonymous";
export const useBacklogChannels = () => {
  const viewer = useViewer();
  return useQuery({ queryKey: [...KEY, "channels", viewer], queryFn: () => apiFetch<BacklogChannel[]>(`${BASE}/channels`), staleTime: 10_000, refetchOnWindowFocus: true });
};
export const useBacklogItems = (channelId: string | null, status: BacklogStatus | null) =>
  useQuery({
    queryKey: [...KEY, "items", channelId, status],
    enabled: Boolean(channelId),
    queryFn: () => apiFetch<BacklogItem[]>(`${BASE}/items?channel_id=${channelId}${status ? `&status=${status}` : ""}`),
  });
export const useBacklogItem = (id: string) => useQuery({ queryKey: [...KEY, "item", id], queryFn: () => apiFetch<BacklogItemDetail>(`${BASE}/items/${id}`) });

function useChanging<Args>(send: (args: Args) => Promise<BacklogItemDetail>) {
  const client = useQueryClient();
  return useMutation({ mutationFn: send, onSuccess: () => void client.invalidateQueries({ queryKey: KEY }) });
}
export const useAddBacklogItem = () => useChanging((data: ItemFields & { channel_id: string }) => apiFetch<BacklogItemDetail>(`${BASE}/items`, json("POST", data)));
export const useChangeBacklogItem = () => useChanging(({ id, data }: { id: string; data: Partial<ItemFields> }) => apiFetch<BacklogItemDetail>(`${BASE}/items/${id}`, json("PATCH", data)));
export const useAcceptBacklogItem = () => useChanging((id: string) => apiFetch<BacklogItemDetail>(`${BASE}/items/${id}/accept`, json("POST")));
export const useRejectBacklogItem = () => useChanging(({ id, reason }: { id: string; reason: string }) => apiFetch<BacklogItemDetail>(`${BASE}/items/${id}/reject`, json("POST", { reason })));
export const useReopenBacklogItem = () => useChanging((id: string) => apiFetch<BacklogItemDetail>(`${BASE}/items/${id}/reopen`, json("POST")));

export interface SuggestStatus {
  ready: boolean;
  message: string | null;
}
/** Is the suggest slot ready? Keyed by the viewed user, fresh for 10 s at most and refetched when the window regains focus, so a stale answer can't leave Get ideas grey. */
export const useSuggestStatus = () => {
  const viewer = useViewer();
  return useQuery({ queryKey: [...KEY, "suggest-status", viewer], queryFn: () => apiFetch<SuggestStatus>(`${BASE}/suggest-status`), staleTime: 10_000, refetchOnWindowFocus: true });
};
/** Ask for ideas: a channel id alone, or with the person's own theme (<= 300 characters) and how many ideas (3 to 5). */
export type SuggestAsk = string | { channelId: string; theme?: string; count?: number };
export const useAskForSuggestions = () =>
  useMutation({
    mutationFn: (ask: SuggestAsk) => {
      const { channelId, ...body } = typeof ask === "string" ? { channelId: ask } : ask;
      return apiFetch<{ queued: boolean; message: string }>(`${BASE}/channels/${channelId}/suggest`, json("POST", Object.keys(body).length ? body : undefined));
    },
  });

export interface AcceptStep {
  on: boolean;
  approver: Person | null;
  role: string | null;
  role_label: string | null;
}
export const useAcceptStep = () => useQuery({ queryKey: [...KEY, "accept-step"], queryFn: () => apiFetch<AcceptStep>(`${BASE}/accept-step`), staleTime: 60_000 });
export function useSaveAcceptStep() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (data: { on: boolean; approver_id: string | null; role: string | null }) => apiFetch<AcceptStep>(`${BASE}/accept-step`, json("PUT", data)),
    onSuccess: () => void client.invalidateQueries({ queryKey: KEY }),
  });
}
export const useApproveBacklogItem = () => useChanging((id: string) => apiFetch<BacklogItemDetail>(`${BASE}/items/${id}/approve`, json("POST")));
export const useDeclineBacklogItem = () => useChanging(({ id, reason }: { id: string; reason: string }) => apiFetch<BacklogItemDetail>(`${BASE}/items/${id}/decline`, json("POST", { reason })));

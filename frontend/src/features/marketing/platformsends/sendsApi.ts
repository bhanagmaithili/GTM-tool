import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The Send to platforms routes (gtm/modules/platform_sends/api.py), hand-typed until the generated client is regenerated. */
const BASE = "/api/v2/platform-sends";
const json = { "Content-Type": "application/json" };
const KEY = ["platform-sends"];

export type Status = "pending" | "held" | "sent" | "failed" | "skipped";
export interface PlatformSummary {
  key: string;
  label: string;
  connected: boolean;
  counts: Record<Status, number>;
}
export interface Summary {
  platforms: PlatformSummary[];
  can_send: boolean;
}
export interface EventRow {
  id: string;
  platform: string;
  person: string;
  company: string | null;
  stage: string;
  stage_label: string;
  event_time: string;
  value: string;
  currency: string;
  identifier_kind: "click_id" | "email_hash" | null;
  identifier: string;
  status: Status;
  reason: string | null;
  attempts: number;
  sent_at: string | null;
}

export const useSummary = () => useQuery({ queryKey: [...KEY, "summary"], queryFn: () => apiFetch<Summary>(`${BASE}/summary`, { method: "GET" }) });
export const useRows = (platform: string) => useQuery({ queryKey: [...KEY, "rows", platform], queryFn: () => apiFetch<{ items: EventRow[] }>(`${BASE}/rows?platform=${platform}`, { method: "GET" }) });

export function useBuild() {
  const client = useQueryClient();
  return useMutation({ mutationFn: () => apiFetch<{ added: number }>(`${BASE}/build`, { method: "POST" }), onSuccess: () => client.invalidateQueries({ queryKey: KEY }) });
}
export function useHold() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, held }: { id: string; held: boolean }) => apiFetch<EventRow>(`${BASE}/rows/${id}/hold`, { method: "PUT", body: JSON.stringify({ held }), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}
export function useSend() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (platform: string) => apiFetch<{ platform: string; sent: number; failed: number; skipped: number; connected: boolean }>(`${BASE}/platforms/${platform}/send`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}

export interface MappingBody {
  values: Record<string, string>;
  deal_stage: Record<string, string>;
  windows: Record<string, number>;
}
export interface MappingView extends MappingBody {
  stages: { id: string; label: string }[];
  events: Record<string, string>;
  platforms: Record<string, string>;
  defaults: MappingBody;
  changed: boolean;
  saved_by: string | null;
  saved_at: string | null;
  can_edit: boolean;
}
/** The Event mapping: what each event is worth, which deal stage makes it, how old an event may be when sent. */
export function useMapping() {
  return useQuery({ queryKey: [...KEY, "mapping"], queryFn: () => apiFetch<MappingView>(`${BASE}/mapping`, { method: "GET" }) });
}
export function useSaveMapping() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: MappingBody) => apiFetch<MappingView>(`${BASE}/mapping`, { method: "PUT", body: JSON.stringify(body), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}
export function useResetMapping() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<MappingView>(`${BASE}/mapping/reset`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The competitor claims API (gtm/modules/competitor_claims/api.py), hand-typed so this page works before the generated client is rebuilt. */
export type ClaimStatus = "draft" | "approved" | "retired" | "expired";
export interface Person {
  id: string;
  name: string;
}
export interface Claim {
  id: string;
  competitor: string;
  claim: string;
  source_url: string | null;
  evidence: string | null;
  seen_on: string;
  expires_on: string;
  external_id: string | null;
  status: ClaimStatus;
  recorded_status: "draft" | "approved" | "retired";
  usable: boolean;
  can_approve: boolean;
  approved_by: Person | null;
  approved_at: string | null;
  created_by: Person | null;
  created_at: string;
  updated_at: string;
}
export interface ClaimEvent {
  id: string;
  kind: string;
  by: Person | null;
  body: string | null;
  created_at: string;
}
export interface ClaimDetail extends Claim {
  events: ClaimEvent[];
}
export interface ClaimDraft {
  competitor: string;
  claim: string;
  source_url?: string | null;
  evidence?: string | null;
  seen_on?: string | null;
  expires_on?: string | null;
}

const BASE = "/api/v2/competitor-claims";
export const claimsKey = [BASE] as const;

export const useClaims = (status?: string, enabled = true) => useQuery({ queryKey: [BASE, "list", status ?? "all"], queryFn: () => apiFetch<Claim[]>(`${BASE}${status ? `?status=${status}` : ""}`), staleTime: 60_000, enabled });
export const useClaim = (id: string) => useQuery({ queryKey: [BASE, "one", id], queryFn: () => apiFetch<ClaimDetail>(`${BASE}/${id}`) });
export const useCompetitors = () => useQuery({ queryKey: [BASE, "competitors"], queryFn: () => apiFetch<string[]>(`${BASE}/competitors`), staleTime: 60_000 });

const post = <T>(path: string, body?: unknown) => apiFetch<T>(`${BASE}${path}`, { method: "POST", ...(body === undefined ? {} : { body: JSON.stringify(body) }) });

export function useClaimActions() {
  const client = useQueryClient();
  const done = () => void client.invalidateQueries({ queryKey: claimsKey });
  const options = { onSuccess: done };
  return {
    create: useMutation({ mutationFn: (data: ClaimDraft) => post<ClaimDetail>("", data), ...options }),
    change: useMutation({ mutationFn: ({ id, data }: { id: string; data: Partial<ClaimDraft> }) => apiFetch<ClaimDetail>(`${BASE}/${id}`, { method: "PATCH", body: JSON.stringify(data) }), ...options }),
    approve: useMutation({ mutationFn: (id: string) => post<ClaimDetail>(`/${id}/approve`), ...options }),
    retire: useMutation({ mutationFn: ({ id, reason }: { id: string; reason: string | null }) => post<ClaimDetail>(`/${id}/retire`, { reason }), ...options }),
  };
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The lead scoring routes (gtm/modules/lead_scoring/api.py), hand-typed until the generated client is regenerated. */
const BASE = "/api/v2/lead-scoring";
const json = { "Content-Type": "application/json" };

export type Band = "hot" | "ready_for_sdr" | "p1_nurture" | "p2_low_priority" | "disqualified";
export interface ScoredPerson {
  lead_id: string;
  name: string;
  company: string | null;
  title: string | null;
  source: string | null;
  band: Band;
  band_label: string;
  profile: number | null;
  activity: number;
  combined: number | null;
  pushed: boolean;
  disqualified_for: string | null;
}
export interface PeopleList {
  items: ScoredPerson[];
  counts: Record<Band, number>;
}
export interface Reason {
  label: string;
  points: number;
}
export interface Why {
  person: ScoredPerson;
  profile: Reason[];
  activity: Reason[];
  history: { at: string; why: string; band: string }[];
  push_reason: string | null;
}

export function usePeople(band: Band | null) {
  return useQuery({ queryKey: ["lead-scoring", "people", band], queryFn: () => apiFetch<PeopleList>(`${BASE}/people${band ? `?band=${band}` : ""}`, { method: "GET" }) });
}

export function useWhy(leadId: string | null) {
  return useQuery({ queryKey: ["lead-scoring", "why", leadId], queryFn: () => apiFetch<Why>(`${BASE}/leads/${leadId}/why`, { method: "GET" }), enabled: !!leadId });
}

/** Score every real lead of the last six months now (the same pass that runs nightly). */
export function useRecompute() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<{ scored: number }>(`${BASE}/recompute`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["lead-scoring"] }),
  });
}

export const PUSH_KINDS = [
  { value: "engaging", label: "Engaging with us" },
  { value: "buying_signal", label: "Known buying signal" },
  { value: "priority_account", label: "Priority account" },
  { value: "other", label: "Other (say why)" },
] as const;
export type PushKind = (typeof PUSH_KINDS)[number]["value"];

/** Push a person to Ready for SDR with one of the four reasons and a line; the score itself is not changed. Routing picks the SDR, who is told. */
export function usePush(leadId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ kind, reason }: { kind: PushKind; reason: string }) => apiFetch<ScoredPerson>(`${BASE}/leads/${leadId}/push`, { method: "POST", body: JSON.stringify({ kind, reason }), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["lead-scoring"] }),
  });
}

export interface PushState {
  pushed: boolean;
  reason: string | null;
  by: string | null;
  at: string | null;
  can_send_back: boolean;
}

/** Whether marketing pushed this person to sales, and whether the person looking is the SDR it went to (who may send it back). */
export function usePushState(leadId: string | null) {
  return useQuery({ queryKey: ["lead-scoring", "push-state", leadId], queryFn: () => apiFetch<PushState>(`${BASE}/leads/${leadId}/push`, { method: "GET" }), enabled: !!leadId, retry: false });
}

/** The SDR sends a pushed person back to marketing, with a reason. */
export function useSendBack(leadId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (reason: string) => apiFetch<PushState>(`${BASE}/leads/${leadId}/send-back`, { method: "POST", body: JSON.stringify({ reason }), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["lead-scoring"] }),
  });
}

export interface WaitingLead {
  lead_id: string;
  name: string;
  company: string | null;
  title: string | null;
  source: string | null;
  marked_by: "AI" | "Rule" | "A person";
  reason: string;
  profile: number | null;
  activity: number;
}

/** Leads the rules or the AI marked Not a fit that no person has confirmed or overturned yet, oldest first. */
export function useNotAFit() {
  return useQuery({ queryKey: ["lead-scoring", "not-a-fit"], queryFn: () => apiFetch<WaitingLead[]>(`${BASE}/not-a-fit`, { method: "GET" }) });
}

/** Confirm a Not a fit (final), or overturn it with a reason (the lead follows the fit path). */
export function useDecideNotAFit() {
  const client = useQueryClient();
  const done = () => client.invalidateQueries({ queryKey: ["lead-scoring"] });
  return {
    confirm: useMutation({ mutationFn: (leadId: string) => apiFetch<{ result: string }>(`${BASE}/leads/${leadId}/confirm-not-a-fit`, { method: "POST" }), onSuccess: done }),
    overturn: useMutation({ mutationFn: ({ leadId, reason }: { leadId: string; reason: string }) => apiFetch<{ result: string }>(`${BASE}/leads/${leadId}/overturn-not-a-fit`, { method: "POST", body: JSON.stringify({ reason }), headers: json }), onSuccess: done }),
  };
}

export type Rules = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any -- the rules are a plain settings map; the editor reads each key by name
export interface RulesView {
  rules: Rules;
  defaults: Rules;
  changed: string[];
  saved_by: string | null;
  saved_at: string | null;
  can_edit: boolean;
}

/** The scoring rules in force (marketing admins). Saving sends only the rules that were changed; each is checked and one that cannot be used refuses the save. */
export function useRules() {
  return useQuery({ queryKey: ["lead-scoring", "rules"], queryFn: () => apiFetch<RulesView>(`${BASE}/rules`, { method: "GET" }) });
}

export function useSaveRules() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (rules: Rules) => apiFetch<RulesView>(`${BASE}/rules`, { method: "PUT", body: JSON.stringify({ rules }), headers: json }),
    onSuccess: (view) => client.setQueryData(["lead-scoring", "rules"], view),
  });
}

export function useResetRules() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<RulesView>(`${BASE}/rules/reset`, { method: "POST" }),
    onSuccess: (view) => client.setQueryData(["lead-scoring", "rules"], view),
  });
}

export interface Me {
  rules: boolean;
  not_a_fit: boolean;
  push: boolean;
  send: boolean;
  budget_change?: boolean;
}
/** What this person may do on Lead scoring, so a button shows only when it works. */
export function useMeCan() {
  return useQuery({ queryKey: ["lead-scoring", "me"], queryFn: () => apiFetch<Me>(`${BASE}/me`, { method: "GET" }), staleTime: 60_000 });
}

export interface PeopleRoles {
  duties: Record<string, string>;
  people: Record<string, string[]>;
  users: { id: string; name: string }[];
}
export function useRoles(enabled: boolean) {
  return useQuery({ queryKey: ["lead-scoring", "roles"], queryFn: () => apiFetch<PeopleRoles>(`${BASE}/roles`, { method: "GET" }), enabled });
}
export function useSaveRoles() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (people: Record<string, string[]>) => apiFetch<PeopleRoles>(`${BASE}/roles`, { method: "PUT", body: JSON.stringify({ people }), headers: json }),
    onSuccess: (view) => { client.setQueryData(["lead-scoring", "roles"], view); client.invalidateQueries({ queryKey: ["lead-scoring", "me"] }); },
  });
}

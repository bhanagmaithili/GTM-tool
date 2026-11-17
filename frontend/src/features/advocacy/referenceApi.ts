import { apiFetch } from "@/shared/api/http";

// TODO(Build): the OpenAPI client doesn't have these routes yet (regenerating it needs docker). Swap for the generated hooks.
const BASE = "/api/v2/advocacy/reference/requests";

export type ReferenceStatus = "asking_agent" | "proposed" | "waiting_owner" | "approved" | "declined" | "call_given" | "cancelled";

export interface ReferenceRequest {
  id: string;
  status: ReferenceStatus;
  need: string;
  industry: string | null;
  region: string | null;
  use_case: string | null;
  for_account: { id: string; name: string } | null;
  requested_by: { id: string; name: string } | null;
  chosen: { account: { id: string; name: string } } | null;
  decision_note: string | null;
  decided_at: string | null;
  call_given_on: string | null;
  can_decide: boolean;
  created_at: string;
}

export const referenceRequests = {
  /** Every request addressed to me, answered or not. */
  mine: () => apiFetch<ReferenceRequest[]>(`${BASE}?addressed_to_me=true`, { method: "GET" }),
  approve: (id: string) => apiFetch<ReferenceRequest>(`${BASE}/${id}/approve`, { method: "POST" }),
  decline: (id: string, note: string | null) => apiFetch<ReferenceRequest>(`${BASE}/${id}/decline`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ note }) }),
};

// The Marketing side (pool, requests I made, candidates, choose, call given). Same TODO(Build): swap for the generated hooks once the client is regenerated.
const ROOT = "/api/v2/advocacy/reference";
const send = (body: unknown) => ({ headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export interface PoolEntry {
  id: string;
  account: { id: string; name: string };
  status: "in_pool" | "paused" | "retired";
  contact_name: string | null;
  contact_title: string | null;
  industry: string | null;
  region: string | null;
  use_cases: string[];
  notes: string | null;
  times_used: number;
  calls_given: number;
  last_used_on: string | null;
  usable: boolean;
  why_not: string | null;
}

export interface PoolChange {
  industry?: string | null;
  region?: string | null;
  use_cases?: string[];
  status?: "in_pool" | "paused" | "retired";
}

export interface ReferenceCandidate {
  pool_id: string;
  account: { id: string; name: string };
  score: number;
  why: string;
  owner: { id: string; name: string } | null;
  times_used: number;
  last_used_on: string | null;
}

export interface ReferenceRequestRow extends ReferenceRequest {
  agent_message: string | null;
  candidates: ReferenceCandidate[];
  owner: { id: string; name: string } | null;
  can_choose: boolean;
  can_mark_call: boolean;
}

export interface UseLine {
  kind: string;
  by: { id: string; name: string } | null;
  body: string | null;
  created_at: string;
}

export interface ReferenceRequestDetail extends ReferenceRequestRow {
  log: UseLine[];
}

export interface ReferenceTally {
  pool: number;
  usable: number;
  requests_open: number;
  calls_given: number;
}

export interface NewRequest {
  need: string;
  for_account_id?: string | null;
  industry?: string | null;
  region?: string | null;
  use_case?: string | null;
}

export const referenceMarketing = {
  tally: () => apiFetch<ReferenceTally>(`${ROOT}/tally`, { method: "GET" }),
  pool: () => apiFetch<PoolEntry[]>(`${ROOT}/pool`, { method: "GET" }),
  addToPool: (account_id: string) => apiFetch<PoolEntry>(`${ROOT}/pool`, { method: "POST", ...send({ account_id }) }),
  changeEntry: (id: string, body: PoolChange) => apiFetch<PoolEntry>(`${ROOT}/pool/${id}`, { method: "PATCH", ...send(body) }),
  requests: () => apiFetch<ReferenceRequestRow[]>(`${ROOT}/requests`, { method: "GET" }),
  detail: (id: string) => apiFetch<ReferenceRequestDetail>(`${ROOT}/requests/${id}`, { method: "GET" }),
  create: (body: NewRequest) => apiFetch<ReferenceRequestDetail>(`${ROOT}/requests`, { method: "POST", ...send(body) }),
  choose: (id: string, pool_id: string) => apiFetch<ReferenceRequestDetail>(`${ROOT}/requests/${id}/choose`, { method: "POST", ...send({ pool_id }) }),
  cancel: (id: string) => apiFetch<ReferenceRequestDetail>(`${ROOT}/requests/${id}/cancel`, { method: "POST" }),
  callGiven: (id: string, on?: string) => apiFetch<ReferenceRequestDetail>(`${ROOT}/requests/${id}/call-given`, { method: "POST", ...send(on ? { on } : {}) }),
};

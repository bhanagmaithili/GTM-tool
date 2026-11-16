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

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The Budget and approvals routes (gtm/modules/marketing_budget/api.py), hand-typed until the generated client is regenerated. Amounts arrive as decimal strings. */
const BASE = "/api/v2/marketing-budget";
const json = { "Content-Type": "application/json" };
const KEY = ["marketing-budget"];

export type Status = "draft" | "to_review" | "sent_back" | "to_ceo" | "asked" | "ready_to_do" | "rejected" | "done";
export type Tab = "to_review" | "sent_back" | "ready_to_do" | "done";
export interface BudgetComment {
  id: string;
  kind: string;
  body: string;
  open: boolean;
  author: string | null;
  at: string;
}
export interface BudgetRequest {
  id: string;
  channel: string;
  month: string;
  from_amount: string;
  to_amount: string;
  currency: string;
  reason: string;
  status: Status;
  above_plan: boolean;
  created_by: string | null;
  created_at: string;
  submitted_at: string | null;
  done_amount: string | null;
  done_by: string | null;
  done_at: string | null;
  open_comments: number;
  mine: boolean;
  comments: BudgetComment[];
}
export interface RequestList {
  items: BudgetRequest[];
  counts: Record<Tab, number>;
}
export interface Overview {
  plan: { fiscal_year: string; start_month: number; annual_total: string; currency: string } | null;
  months: string[];
  channels: string[];
  lines: Record<string, Record<string, string>>;
  month_totals: Record<string, string>;
  year_total: string;
  over_plan: boolean;
  can_edit: boolean;
  can_decide: boolean;
  is_ceo: boolean;
}

export const useOverview = () => useQuery({ queryKey: [...KEY, "overview"], queryFn: () => apiFetch<Overview>(`${BASE}/overview`, { method: "GET" }) });
export const useRequests = (tab: Tab) => useQuery({ queryKey: [...KEY, "requests", tab], queryFn: () => apiFetch<RequestList>(`${BASE}/requests?tab=${tab}`, { method: "GET" }) });
export const useCounts = () => useQuery({ queryKey: [...KEY, "counts"], queryFn: () => apiFetch<RequestList>(`${BASE}/requests?tab=to_review`, { method: "GET" }) });
export const useRequest = (id: string | null) => useQuery({ queryKey: [...KEY, "request", id], queryFn: () => apiFetch<BudgetRequest>(`${BASE}/requests/${id}`, { method: "GET" }), enabled: !!id });

function useAct<T>(path: (id: string, body: T) => string, method: "POST" | "PUT", payload: (body: T) => unknown = () => undefined) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: T }) => {
      const sent = payload(body);
      return apiFetch<BudgetRequest>(path(id, body), { method, body: sent === undefined ? undefined : JSON.stringify(sent), headers: json });
    },
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}

export const useCreateRequest = () => useAct<{ channel: string; month: string; to_amount: string; reason: string }>(() => `${BASE}/requests`, "POST", (b) => b);
export const useEditRequest = () => useAct<{ to_amount?: string; reason?: string }>((id) => `${BASE}/requests/${id}`, "PUT", (b) => b);
export const useSubmit = () => useAct<null>((id) => `${BASE}/requests/${id}/submit`, "POST");
export const useSendBack = () => useAct<{ comment: string }>((id) => `${BASE}/requests/${id}/send-back`, "POST", (b) => b);
export const useApprove = () => useAct<{ anyway: boolean }>((id) => `${BASE}/requests/${id}/approve`, "POST", (b) => b);
export const useCeo = () => useAct<{ action: "approve" | "reject" | "ask"; comment?: string }>((id) => `${BASE}/requests/${id}/ceo`, "POST", (b) => b);
export const useComment = () => useAct<{ comment: string }>((id) => `${BASE}/requests/${id}/comments`, "POST", (b) => b);
export const useResolve = () => useAct<{ commentId: string }>((id, b) => `${BASE}/requests/${id}/comments/${b.commentId}/resolve`, "POST");
export const useDone = () => useAct<{ new_amount: string }>((id) => `${BASE}/requests/${id}/done`, "POST", (b) => b);

export function useSetLine() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { channel: string; month: string; amount: string }) => apiFetch<Overview>(`${BASE}/lines`, { method: "PUT", body: JSON.stringify(body), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}

export function useSetPlan() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { fiscal_year: string; annual_total: string; start_month: number }) => apiFetch(`${BASE}/plan`, { method: "PUT", body: JSON.stringify(body), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}

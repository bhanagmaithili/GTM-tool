import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The Email replies routes (gtm/modules/email_replies/api.py), hand-typed until the generated client is regenerated. */
const BASE = "/api/v2/email-replies";
const json = { "Content-Type": "application/json" };
const KEY = ["email-replies"];

export const LABELS: [string, string][] = [["interested", "Interested"], ["meeting", "Wants a meeting"], ["question", "Question"], ["not_now", "Not now"], ["not_interested", "Not interested"], ["remove", "Asks to be removed"], ["wrong_person", "Wrong person"], ["unclear", "Unclear"]];
export interface EmailReply {
  id: string;
  from_email: string;
  subject: string | null;
  answered_subject: string | null;
  preview: string | null;
  body: string | null;
  received_at: string;
  mailbox_kind: "sdr" | "ae" | "mass" | "abm";
  owner: string | null;
  mine: boolean;
  verdict: "bounce" | "auto" | "real";
  kind: string;
  label: string | null;
  confidence: number | null;
  basis: string | null;
  labelled_by: "rules" | "ai" | "person" | null;
  state: "placed" | "to_sort" | "lead_made" | "not_lead";
  reason: string | null;
  note: string | null;
  lead_id: string | null;
}
export interface ReplyList {
  items: EmailReply[];
  to_sort_mine: number;
  to_sort_all: number | null;
  labels_changed: number;
  labelled: number;
}

export const useReplies = (scope: "mine" | "all") => useQuery({ queryKey: [...KEY, scope], queryFn: () => apiFetch<ReplyList>(`${BASE}?scope=${scope}&state=to_sort`, { method: "GET" }) });
export const useReplyCount = () => useQuery({ queryKey: [...KEY, "count"], queryFn: () => apiFetch<ReplyList>(`${BASE}?scope=mine&state=to_sort&limit=1`, { method: "GET" }), staleTime: 60_000 });

function useAct<T>(path: (id: string) => string, method: "POST" | "PUT", body: (v: T) => unknown = () => undefined) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, value }: { id: string; value: T }) => {
      const sent = body(value);
      return apiFetch<EmailReply>(path(id), { method, body: sent === undefined ? undefined : JSON.stringify(sent), headers: json });
    },
    onSuccess: () => { client.invalidateQueries({ queryKey: KEY }); client.invalidateQueries({ queryKey: ["lead-scoring"] }); },
  });
}
export const useMakeLead = () => useAct<null>((id) => `${BASE}/${id}/make-lead`, "POST");
export const useNotLead = () => useAct<string>((id) => `${BASE}/${id}/not-lead`, "POST", (reason) => ({ reason }));
export const useRelabel = () => useAct<string>((id) => `${BASE}/${id}/label`, "PUT", (label) => ({ label }));

export function useBrevoToken() {
  return useMutation({ mutationFn: () => apiFetch<{ token: string; path: string }>("/api/v2/email-events/brevo/token", { method: "POST" }) });
}

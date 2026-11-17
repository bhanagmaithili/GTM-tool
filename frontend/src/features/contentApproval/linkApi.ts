import { useMutation, useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** What an approval link shows its approver (POST /content-pieces/link/view, gtm/modules/content/posting.py): hand-typed until the generated client is regenerated. */
export interface LinkView {
  piece_id: string;
  title: string;
  kind: string;
  body: string;
  requested_by: { id: string; name: string } | null;
  step: string | null;
  status: string;
}

const post = <T,>(path: string, body: unknown) => apiFetch<T>(`/api/v2/content-pieces/${path}`, { method: "POST", body: JSON.stringify(body) });

/** Read the link: the one piece it is for. Reading does not use the link up. */
export const useViewApprovalLink = (token: string | null) =>
  useQuery({ queryKey: ["content-approval-link", token], enabled: Boolean(token), retry: false, queryFn: () => post<LinkView>("link/view", { token }) });

export const useApproveByApprovalLink = () => useMutation({ mutationFn: ({ token }: { token: string }) => post<{ status: string; title: string }>("approve-by-link", { token }) });

export const useSendBackByApprovalLink = () => useMutation({ mutationFn: ({ token, body }: { token: string; body: string }) => post<{ status: string; title: string }>("send-back-by-link", { token, body }) });

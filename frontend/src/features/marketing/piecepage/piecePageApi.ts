import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The piece page's door (gtm/modules/content_publish/api.py), hand-typed until the generated client is regenerated on the assembled tip. The page's buttons use the existing content-piece calls, not this. */
export interface FlowStep {
  label: string;
  kind: string;
  person: string | null;
}

export const usePieceDoor = (pieceId: string) =>
  useQuery({
    queryKey: ["/api/v2/content-publish", pieceId, "page"],
    queryFn: () => apiFetch<{ open: boolean; needs_attention?: string | null; steps?: FlowStep[]; is_test?: boolean }>(`/api/v2/content-publish/${pieceId}/page`),
    retry: false,
  });

export interface AccountWithOwner {
  id: string;
  name: string;
  owner: string | null;
}

/** The customer accounts that have an owner, by name (for a piece whose approval goes to the account owner). Read only. */
export const useAccountsWithOwner = (q: string) =>
  useQuery({
    queryKey: ["/api/v2/content-publish", "accounts", q],
    queryFn: async () => {
      const found = await apiFetch<AccountWithOwner[]>(`/api/v2/content-publish/accounts${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ""}`);
      return Array.isArray(found) ? found : [];
    },
    retry: false,
  });

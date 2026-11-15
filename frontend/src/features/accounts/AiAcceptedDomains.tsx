import { useQueryClient } from "@tanstack/react-query";
import { Sparkles, X } from "lucide-react";

import { getListAiAcceptedDomainsQueryKey, useListAiAcceptedDomains, useRemoveAiAcceptedDomain } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Tag, toast } from "@/shared/ui";
import { useRefreshAccounts } from "./useRefreshAccounts";

/**
 * Email domains the AI check accepted for this account, so people on them aren't flagged as "at another company".
 * They are not the account's own domains: they decide no ownership. Anyone who can edit the account can remove one, and it is never accepted again.
 */
export function AiAcceptedDomains({ accountId, canEdit }: { accountId: string; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const refresh = useRefreshAccounts();
  const accepted = useListAiAcceptedDomains(accountId);
  const remove = useRemoveAiAcceptedDomain({
    mutation: {
      onSuccess: (left, { domain }) => {
        queryClient.setQueryData(getListAiAcceptedDomainsQueryKey(accountId), left);
        refresh(accountId);
        // Their people's flags and the prospect lists read the same answer, so they are read again too.
        void queryClient.invalidateQueries({ predicate: (query) => /prospects|email-check/.test(String(query.queryKey[0])) });
        toast.success(`${domain} removed`, { description: "People on it are flagged again, and the AI won't accept it for this account again." });
      },
      onError: (error: unknown) => toast.error(isApiError(error) ? error.message : "Couldn't remove the domain"),
    },
  });
  return (
    <>
      {(accepted.data ?? []).map((found) => (
        <Tag key={found.domain} color="blue" data-tour="ai-accepted-domain" title={`Accepted by AI${found.reason ? `: ${found.reason}` : ""}`}>
          <Sparkles aria-hidden className="mr-1 inline size-3" />
          {found.domain} · Accepted by AI
          {canEdit ? (
            <button type="button" aria-label={`Remove ${found.domain}, accepted by AI`} className="-mr-1 ml-0.5 rounded hover:text-fg" disabled={remove.isPending} onClick={() => remove.mutate({ accountId, domain: found.domain })}>
              <X className="size-3" />
            </button>
          ) : null}
        </Tag>
      ))}
    </>
  );
}

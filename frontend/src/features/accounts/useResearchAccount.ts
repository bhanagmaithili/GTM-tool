import { useMutation, useQueryClient } from "@tanstack/react-query";

import { getGetAccountResearchQueryKey, getGetAccountSignalsQueryKey } from "@/shared/api/generated/accounts/accounts";
import { isApiError } from "@/shared/api/http";
import { researchAccount } from "@/shared/api/legacyAccounts";
import { toast } from "@/shared/ui";
import { useRefreshAccounts } from "./useRefreshAccounts";

// Research runs in the background for 15-60 seconds; look again a couple of times.
const RESEARCH_CHECKS = [30_000, 75_000];

/** Research the account with Claude from the web and its own prospects (no Apollo or Hunter credits). */
export function useResearchAccount(accountId: string) {
  const queryClient = useQueryClient();
  const refresh = useRefreshAccounts();
  return useMutation({
    mutationFn: () => researchAccount(accountId),
    onSuccess: () => {
      toast.success("Researching this account", { description: "The brief, buying signals and ICP score fill in within a minute or two." });
      for (const delay of RESEARCH_CHECKS) {
        window.setTimeout(() => {
          refresh(accountId);
          for (const key of [getGetAccountSignalsQueryKey(accountId), getGetAccountResearchQueryKey(accountId)]) void queryClient.invalidateQueries({ queryKey: key });
        }, delay);
      }
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't start the research"),
  });
}

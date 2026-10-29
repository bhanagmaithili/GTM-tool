import { useMutation, useQueryClient } from "@tanstack/react-query";

import { getGetAccountResearchQueryKey, startAccountResearch } from "@/shared/api/generated/accounts/accounts";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";

/** Research the account with Claude: the web, our CRM history and Beacon's knowledge (no Apollo or Hunter credits). The research
 * card follows the run until it's done. */
export function useResearchAccount(accountId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => startAccountResearch(accountId),
    onSuccess: () => {
      toast.success("Researching this account", { description: "About a minute or two. Every point will link to its source." });
      void queryClient.invalidateQueries({ queryKey: getGetAccountResearchQueryKey(accountId) });
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't start the research"),
  });
}

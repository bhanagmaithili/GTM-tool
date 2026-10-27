import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { getGetMarketingSummaryQueryKey, getListMarketingAccountsQueryKey, getListMarketingDealsQueryKey } from "@/shared/api/generated/marketing/marketing";
import { useRefreshAccounts } from "@/features/accounts/useRefreshAccounts";

/** Refresh the marketing numbers and the account lists after a hand-off, a move or a new lead. */
export function useRefreshMarketing() {
  const queryClient = useQueryClient();
  const refreshAccounts = useRefreshAccounts();
  return useCallback(() => {
    for (const key of [getGetMarketingSummaryQueryKey(), getListMarketingAccountsQueryKey(), getListMarketingDealsQueryKey()]) {
      void queryClient.invalidateQueries({ queryKey: key });
    }
    refreshAccounts();
  }, [queryClient, refreshAccounts]);
}

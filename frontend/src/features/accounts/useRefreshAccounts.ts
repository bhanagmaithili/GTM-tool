import { useQueryClient } from "@tanstack/react-query";

import {
  getGetAccountHistoryQueryKey,
  getGetAccountQueryKey,
  getGetAccountSummaryQueryKey,
  getListAccountsQueryKey,
} from "@/shared/api/generated/accounts/accounts";

/** Refresh every view of accounts after a change made outside their own queries. */
export function useRefreshAccounts() {
  const queryClient = useQueryClient();
  return (accountId?: string) => {
    const keys = [
      getListAccountsQueryKey(),
      getGetAccountSummaryQueryKey(),
      ...(accountId ? [getGetAccountQueryKey(accountId), getGetAccountHistoryQueryKey(accountId)] : []),
    ];
    for (const key of keys) void queryClient.invalidateQueries({ queryKey: key });
  };
}

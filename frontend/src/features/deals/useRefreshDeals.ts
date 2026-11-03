import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import {
  getGetDealEngagementQueryKey,
  getGetDealHistoryQueryKey,
  getGetDealOptionsQueryKey,
  getGetDealQueryKey,
  getListDealsQueryKey,
} from "@/shared/api/generated/deals/deals";
import { getGetDealReadinessQueryKey, getListPendingMeddpiccQueryKey } from "@/shared/api/generated/meddpicc/meddpicc";
import { getGetDealTimelineQueryKey } from "@/shared/api/generated/timeline/timeline";

/** Refresh every view of deals after a change made through the classic write path. */
export function useRefreshDeals() {
  const queryClient = useQueryClient();
  return useCallback(
    (dealId?: string) => {
      const keys = [
        getListDealsQueryKey(),
        getGetDealOptionsQueryKey(),
        getListPendingMeddpiccQueryKey(),
        ...(dealId ? [getGetDealQueryKey(dealId), getGetDealHistoryQueryKey(dealId), getGetDealTimelineQueryKey(dealId), getGetDealEngagementQueryKey(dealId), getGetDealReadinessQueryKey(dealId)] : []),
      ];
      for (const key of keys) void queryClient.invalidateQueries({ queryKey: key });
    },
    [queryClient],
  );
}

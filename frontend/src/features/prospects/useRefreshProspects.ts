import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import {
  getGetProspectEngagementQueryKey,
  getGetProspectHistoryQueryKey,
  getGetProspectQueryKey,
  getGetProspectSummaryQueryKey,
  getListProspectsQueryKey,
} from "@/shared/api/generated/prospects/prospects";
import { getGetProspectTimelineQueryKey } from "@/shared/api/generated/timeline/timeline";

/** Refresh every view of prospects after a change made outside their own queries. */
export function useRefreshProspects() {
  const queryClient = useQueryClient();
  return useCallback(
    (prospectId?: string) => {
      const keys = [
        getListProspectsQueryKey(),
        getGetProspectSummaryQueryKey(),
        ...(prospectId
          ? [getGetProspectQueryKey(prospectId), getGetProspectHistoryQueryKey(prospectId), getGetProspectTimelineQueryKey(prospectId), getGetProspectEngagementQueryKey(prospectId)]
          : []),
      ];
      for (const key of keys) void queryClient.invalidateQueries({ queryKey: key });
    },
    [queryClient],
  );
}

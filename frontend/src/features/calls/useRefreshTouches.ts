import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { useRefreshDeals } from "@/features/deals/useRefreshDeals";
import { useRefreshProspects } from "@/features/prospects/useRefreshProspects";
import { getListCallsQueryKey } from "@/shared/api/generated/calls/calls";
import { getGetMyDayQueryKey } from "@/shared/api/generated/my-day/my-day";
import { getGetProspectOutreachQueryKey } from "@/shared/api/generated/outreach/outreach";
import { getGetTaskCountQueryKey, getGetTaskQueueQueryKey, getListRecordTasksQueryKey } from "@/shared/api/generated/tasks/tasks";

/** After a call or a touch: the prospect, their outreach, the call history, tasks and My day, and any deal it touched. */
export function useRefreshTouches() {
  const queryClient = useQueryClient();
  const refreshProspects = useRefreshProspects();
  const refreshDeals = useRefreshDeals();
  return useCallback(
    ({ prospectId, dealId }: { prospectId?: string | null; dealId?: string | null }) => {
      // A logged call or touch can complete a sequence step and clear a follow-up.
      for (const key of [getListCallsQueryKey(), getGetMyDayQueryKey(), getGetTaskQueueQueryKey(), getGetTaskCountQueryKey(), getListRecordTasksQueryKey(), ["shell", "open-tasks"]]) {
        void queryClient.invalidateQueries({ queryKey: key });
      }
      if (prospectId) {
        void queryClient.invalidateQueries({ queryKey: getGetProspectOutreachQueryKey(prospectId) });
        refreshProspects(prospectId);
      }
      // A booked meeting can link the prospect to a deal and move its account.
      refreshDeals(dealId ?? undefined);
    },
    [queryClient, refreshDeals, refreshProspects],
  );
}

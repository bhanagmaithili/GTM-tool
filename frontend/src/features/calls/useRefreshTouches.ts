import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { useRefreshDeals } from "@/features/deals/useRefreshDeals";
import { useRefreshProspects } from "@/features/prospects/useRefreshProspects";
import { getListCallsQueryKey } from "@/shared/api/generated/calls/calls";
import { getGetProspectOutreachQueryKey } from "@/shared/api/generated/outreach/outreach";

/** After a call or a touch: the prospect, their outreach, the call history and any deal it touched. */
export function useRefreshTouches() {
  const queryClient = useQueryClient();
  const refreshProspects = useRefreshProspects();
  const refreshDeals = useRefreshDeals();
  return useCallback(
    ({ prospectId, dealId }: { prospectId?: string | null; dealId?: string | null }) => {
      void queryClient.invalidateQueries({ queryKey: getListCallsQueryKey() });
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

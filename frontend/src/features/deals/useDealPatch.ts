import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { getGetDealQueryKey } from "@/shared/api/generated/deals/deals";
import { isApiError } from "@/shared/api/http";
import { updateDeal, type DealWrite } from "@/shared/api/legacy";
import { toast } from "@/shared/ui";
import { useRefreshDeals } from "./useRefreshDeals";

/**
 * Save part of a deal through the classic write path, so the timeline gets its
 * field-change entries, a next step gets a due date, and boards refresh live.
 * Only the changed field is sent; MEDDPICC edits merge key by key.
 */
export function useDealPatch(dealId: string) {
  const queryClient = useQueryClient();
  const refresh = useRefreshDeals();
  return useCallback(
    async (patch: DealWrite) => {
      try {
        await updateDeal(dealId, patch);
        await queryClient.invalidateQueries({ queryKey: getGetDealQueryKey(dealId) });
        refresh(dealId);
      } catch (error) {
        toast.error(isApiError(error) ? error.message : "Couldn't save that change");
        throw error;
      }
    },
    [dealId, queryClient, refresh],
  );
}

export type SaveDeal = ReturnType<typeof useDealPatch>;

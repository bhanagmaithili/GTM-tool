import { useQueries } from "@tanstack/react-query";

import { getListProspectsQueryOptions } from "@/shared/api/generated/prospects/prospects";
import { blankListState, toQuery } from "./useProspectListState";
import { applyView, type View } from "./views";

/** How many people each visible view holds: its own one-row list call, so the number matches the list. */
export function useViewCounts(views: (Pick<View, "patch"> & { id: string })[], enabled: boolean): Partial<Record<string, number>> {
  const results = useQueries({
    queries: views.map((view) => getListProspectsQueryOptions({ ...toQuery(applyView(blankListState(), view), false), limit: 1 }, { query: { enabled, staleTime: 60_000 } })),
  });
  return Object.fromEntries(views.map((view, index) => [view.id, results[index]?.data?.total]));
}

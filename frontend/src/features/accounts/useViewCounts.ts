import { useQueries } from "@tanstack/react-query";

import { getListAccountsQueryOptions } from "@/shared/api/generated/accounts/accounts";
import { blankListState, toQuery } from "./useAccountListState";
import { applyView, type View } from "./views";

/** How many accounts each visible view holds: its own one-row list call, so the number matches the list. */
export function useViewCounts(views: (Pick<View, "patch"> & { id: string })[], enabled: boolean): Partial<Record<string, number>> {
  const results = useQueries({
    queries: views.map((view) => getListAccountsQueryOptions({ ...toQuery(applyView(blankListState(), view), false), limit: 1 }, { query: { staleTime: 60_000, enabled } })),
  });
  return Object.fromEntries(views.map((view, index) => [view.id, results[index]?.data?.total]));
}

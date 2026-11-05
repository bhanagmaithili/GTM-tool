import { useMemo, useState } from "react";

import { planRun, useCallBlock } from "@/features/calls/useCallBlock";
import type { ProspectListItem, ListProspectsParams, PicklistOption } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";
import { fetchMatching } from "./useProspectSelection";
import { PAGE_SIZE } from "./useProspectListState";

/** A run of calls leaves out anyone marked do not contact, a number we know is wrong, and people nobody has given a title yet. */
export const isCallable = (p: ProspectListItem) => !p.do_not_contact && p.phone_status !== "invalid" && Boolean(p.phone) && Boolean(p.title);

/**
 * Calling runs down everything the search and view found, not only the page on screen (Rakesh, 5 Nov: many accounts at once), capped at
 * one run's worth. A run past one page asks first, with the count (and the cap, if the list is bigger).
 */
export function useCallRun(page: { items: ProspectListItem[]; total: number } | undefined, filters: ListProspectsParams, sort: string, statuses: PicklistOption[] | undefined) {
  const callable = useMemo(() => page?.items.filter(isCallable), [page?.items]);
  const block = useCallBlock(callable, statuses);
  const [confirm, setConfirm] = useState<{ rows: ProspectListItem[]; total: number } | null>(null);
  const start = async () => {
    try {
      const wide = Boolean(page && page.total > page.items.length);
      const everyone = wide ? (await fetchMatching({ ...filters, sort } as ListProspectsParams)).filter(isCallable) : (callable ?? []);
      const run = planRun(everyone, statuses);
      if (!run.rows.length) toast.info("Nobody in this list can be called.");
      else if (run.total > PAGE_SIZE) setConfirm(run);
      else block.startWith(run.rows);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't load the list to call");
    }
  };
  return {
    block,
    start,
    confirm,
    cancel: () => setConfirm(null),
    confirmed: () => {
      if (confirm) block.startWith(confirm.rows);
      setConfirm(null);
    },
  };
}

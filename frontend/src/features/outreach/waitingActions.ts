import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import type { WaitingItem } from "@/shared/api/generated/model";
import { getGetReviewCountQueryKey, getGetReviewPageQueryKey, outreachWaitingEnd, outreachWaitingKeep } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";

export type Waiter = { enrollment_id: string; key: string };
export const asItems = (people: Waiter[]): WaitingItem[] => people.map((one) => ({ enrollment_id: one.enrollment_id, key: one.key }));

/** End campaign and Keep waiting on people who haven't started: the rep's own click, then the page is read again. Whoever's reason changed meanwhile is left alone and said so. */
export function useWaitingActions(onChanged: () => void) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const run = async (call: typeof outreachWaitingEnd, people: Waiter[], doneWords: (count: number) => string): Promise<boolean> => {
    setBusy(true);
    try {
      const result = await call({ items: asItems(people) });
      await Promise.all([queryClient.invalidateQueries({ queryKey: getGetReviewPageQueryKey() }), queryClient.invalidateQueries({ queryKey: getGetReviewCountQueryKey() })]);
      onChanged();
      toast.success(doneWords(result.done), { description: result.skipped ? `${result.skipped} left alone: their reason had changed since you looked.` : undefined });
      return true;
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't go through");
      return false;
    } finally {
      setBusy(false);
    }
  };
  return {
    busy,
    end: (people: Waiter[]) => run(outreachWaitingEnd, people, (count) => (count === 1 ? "Campaign ended" : `${count} campaigns ended`)),
    keep: (people: Waiter[]) => run(outreachWaitingKeep, people, () => "Kept waiting. It comes back if the reason changes"),
  };
}

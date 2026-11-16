import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import type { MyDayAnswer, MyDayTab, MyDayTag } from "./types";

const MINUTE = 60_000;

export const myDayKey = (tab: MyDayTab, tag: MyDayTag | "", tz: string) => ["marketing", "my-day", tab, tag, tz] as const;

/** GET /marketing/my-day: one deduped list for the tab, grouped by time by the server. */
export function useMarketingMyDay(tab: MyDayTab, tag: MyDayTag | "", tz: string) {
  const params = new URLSearchParams({ tab, tz });
  if (tag) params.set("tag", tag);
  return useQuery({
    queryKey: myDayKey(tab, tag, tz),
    queryFn: () => apiFetch<MyDayAnswer>(`/api/v2/marketing/my-day?${params.toString()}`),
    staleTime: MINUTE,
  });
}

import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import type { MyDayAnswer, MyDayTab, MyDayTag } from "./types";

const MINUTE = 60_000;

export const myDayKey = (tab: MyDayTab, tag: MyDayTag | "", tz: string) => ["marketing", "my-day", tab, tag, tz] as const;

/** The one place the my-day URL is built (with the /api/v2 prefix), so no tab can call a path the SPA answers with index.html. */
export const myDayUrl = (tab: string, tz: string, tag?: string): string => {
  const params = new URLSearchParams({ tab, tz });
  if (tag) params.set("tag", tag);
  return `/api/v2/marketing/my-day?${params.toString()}`;
};

/** GET /marketing/my-day: one deduped list for the tab, grouped by time by the server. */
export function useMarketingMyDay(tab: MyDayTab, tag: MyDayTag | "", tz: string) {
  return useQuery({
    queryKey: myDayKey(tab, tag, tz),
    queryFn: () => apiFetch<MyDayAnswer>(myDayUrl(tab, tz, tag)),
    staleTime: MINUTE,
  });
}

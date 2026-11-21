import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import type { TriggeredAnswer } from "./triggeredTypes";

const MINUTE = 60_000;

export const triggeredKey = (tz: string) => ["marketing", "content-myday", tz] as const;
export const triggeredUrl = (tz: string): string => `/api/v2/content-myday/items?${new URLSearchParams({ tz }).toString()}`;

/** GET /content-myday/items: the triggered current step on this person, for channels with the new flow on. Empty when the flag is off. */
export function useTriggeredSteps(tz: string) {
  return useQuery({ queryKey: triggeredKey(tz), queryFn: () => apiFetch<TriggeredAnswer>(triggeredUrl(tz)), staleTime: MINUTE });
}

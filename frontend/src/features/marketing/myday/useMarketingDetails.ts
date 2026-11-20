import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

type Plain = { details: string | null; title?: string | null };

function usePlain(taskId: string | null): Plain | undefined {
  const { data } = useQuery({
    queryKey: ["marketing", "task-details", taskId],
    queryFn: () => apiFetch<Plain>(`/api/v2/marketing/my-day/tasks/${taskId}/details`),
    enabled: !!taskId,
    staleTime: 30_000,
  });
  return data;
}

/** The Marketing drawer's Details text in plain words, cleaned by the server (the same rules as the My day task lines). null while loading and when nothing readable is left. Display only. */
export function useMarketingDetails(taskId: string | null): string | null {
  return usePlain(taskId)?.details ?? null;
}

/** The drawer's title: the same words the My day row shows (one server function). null while loading, so the stored title shows until it arrives. Display only. */
export function useMarketingTitle(taskId: string | null): string | null {
  return usePlain(taskId)?.title ?? null;
}

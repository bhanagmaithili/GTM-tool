import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The Marketing drawer's Details text in plain words, cleaned by the server (the same rules as the My day task lines). null while loading and when nothing readable is left. Display only. */
export function useMarketingDetails(taskId: string | null): string | null {
  const { data } = useQuery({
    queryKey: ["marketing", "task-details", taskId],
    queryFn: () => apiFetch<{ details: string | null }>(`/api/v2/marketing/my-day/tasks/${taskId}/details`),
    enabled: !!taskId,
    staleTime: 30_000,
  });
  return data?.details ?? null;
}

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import type { BacklogItemDetail } from "./backlogApi";

const BASE = "/api/v2/marketing-backlog";

/** Move an Up next idea one place up. The top idea is the one the channel's next run takes (the backend swaps their accepted_at; 409 when the order changed under you). */
export function useMoveUpBacklogItem() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiFetch<BacklogItemDetail>(`${BASE}/items/${id}/move-up`, { method: "POST" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: [BASE] }),
  });
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The two admin switches for My day as the to-do list (gtm/modules/marketing_backlog/todo_api.py). Admins only: anyone else gets a 403, so the card is only mounted for admins. */
export interface TodoSettings {
  todo_on: boolean;
  auto_suggest_on: boolean;
  slot_ready: boolean;
  would_ask: number;
  would_ask_channels: string[];
}
const URL = "/api/v2/marketing-backlog/todo-settings";
const KEY = ["marketing-backlog", "todo-settings"];

export const useTodoSettings = (enabled: boolean) => useQuery({ queryKey: KEY, queryFn: () => apiFetch<TodoSettings>(URL), enabled, staleTime: 10_000 });

export function useSaveTodoSettings() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (data: Partial<Pick<TodoSettings, "todo_on" | "auto_suggest_on">>) => apiFetch<TodoSettings>(URL, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }),
    onSuccess: (data) => client.setQueryData(KEY, data),
  });
}

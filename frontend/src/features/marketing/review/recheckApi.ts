import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

const BASE = "/api/v2/content-pieces";

/** Every cached piece (the list and the open one) is read again, so the new verdict and the "checking" state show without a reload. */
export function refreshPieces(client: QueryClient) {
  return client.invalidateQueries({ predicate: (query) => typeof query.queryKey[0] === "string" && query.queryKey[0].startsWith(BASE) });
}

/** Ask the Checker to read this draft again as it is now: one paid Studio run (the caller asks first). 409 with a plain reason when one is running, the text was already checked, or the Checker is off. */
export function useRecheckContentPiece() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiFetch<unknown>(`${BASE}/${id}/recheck`, { method: "POST" }),
    onSuccess: () => void refreshPieces(client),
  });
}

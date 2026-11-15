import { hashKey, QueryClient } from "@tanstack/react-query";

import { requestWorkspace } from "@/shared/session/workspace";

import { isApiError } from "./http";

/** A Partnerships page's answers are kept apart from the same sales call's: same key, other rows (spec 46.2). */
export function workspaceHash(queryKey: readonly unknown[]): string {
  const url = typeof queryKey[0] === "string" ? queryKey[0] : undefined;
  return hashKey(requestWorkspace(url) !== "sales" ? [requestWorkspace(url), ...queryKey] : queryKey);
}

/**
 * Defaults for every /api/v2 query: no refetch on window focus, and retries only
 * for network and 5xx failures. A 4xx won't fix itself on retry.
 */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        queryKeyHashFn: workspaceHash,
        refetchOnWindowFocus: false,
        retry: (failureCount, error) => failureCount < 2 && (!isApiError(error) || error.status >= 500),
        retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 8000),
      },
      mutations: { retry: false },
    },
  });
}

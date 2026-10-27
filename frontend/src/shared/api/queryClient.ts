import { QueryClient } from "@tanstack/react-query";

import { isApiError } from "./http";

/**
 * Defaults for every /api/v2 query: no refetch on window focus, and retries only
 * for network and 5xx failures. A 4xx won't fix itself on retry.
 */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        retry: (failureCount, error) => failureCount < 2 && (!isApiError(error) || error.status >= 500),
        retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 8000),
      },
      mutations: { retry: false },
    },
  });
}

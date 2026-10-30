import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { isApiError } from "@/shared/api/http";
import type { ReviewResult } from "@/shared/api/generated/model";
import { toast } from "@/shared/ui";

const SOURCING = /^\/api\/v2\/sourcing\//;

/** Everything sourcing shows can change after a decision: queues, counts, the backlog, the sidebar badge. */
export function useRefreshSourcing() {
  const queryClient = useQueryClient();
  return useCallback(() => {
    void queryClient.invalidateQueries({ predicate: (query) => typeof query.queryKey[0] === "string" && SOURCING.test(query.queryKey[0]) });
  }, [queryClient]);
}

/** Say what happened, including anything it couldn't do and why. */
export function reportResult(result: ReviewResult, done: (count: number) => string) {
  if (result.changed) toast.success(done(result.changed));
  if (result.skipped.length) {
    const first = result.skipped[0];
    const more = result.skipped.length > 1 ? ` and ${result.skipped.length - 1} more` : "";
    toast.info(`${first.company}${more} left as they were`, { description: first.reason });
  }
}

export function reportError(error: unknown, fallback: string) {
  toast.error(isApiError(error) ? error.message : fallback);
}

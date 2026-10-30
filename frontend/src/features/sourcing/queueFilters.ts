import type { ListSourcingQueueParams, ListSourcingQueueSort } from "@/shared/api/generated/model";

/** What the URL says the queue is filtered by. The export reads the same. */
export function queueFiltersFrom(params: URLSearchParams): Omit<ListSourcingQueueParams, "section" | "motion" | "limit" | "offset"> {
  const number = (key: string) => (params.get(key) ? Number(params.get(key)) : undefined);
  return {
    verdict: params.get("verdict") || undefined,
    tier: params.get("tier") || undefined,
    fit_type: params.get("fit") || undefined,
    source: params.get("source") || undefined,
    min_intent: number("intent"),
    round: number("round"),
    q: params.get("q") || undefined,
    show_test: params.get("test") === "1" || undefined,
    sort: (params.get("sort") as ListSourcingQueueSort | null) || undefined,
  };
}

import type { ListSourcingQueueParams, ListSourcingQueueSort } from "@/shared/api/generated/model";

/** What the URL says the queue is filtered by. The export reads the same. */
export function queueFiltersFrom(params: URLSearchParams): Omit<ListSourcingQueueParams, "section" | "motion" | "limit" | "offset"> {
  const number = (key: string) => (params.get(key) ? Number(params.get(key)) : undefined);
  const text = (key: string) => params.get(key) || undefined;
  const flag = (key: string) => params.get(key) === "1" || undefined;
  const categories = params.getAll("category");
  return {
    verdict: text("verdict"),
    tier: text("tier"),
    fit_type: text("fit"),
    confidence: text("confidence"),
    money_band: text("band"),
    ownership: text("ownership"),
    region: text("region"),
    category: categories.length ? categories : undefined,
    negative: text("negative"),
    source: text("source"),
    min_icp_fit: number("icp"),
    min_intent: number("intent"),
    min_revenue_usd: number("revenue"),
    min_funding_usd: number("funding"),
    round_within_months: number("round_within"),
    min_impl_months: number("cycle"),
    round: number("round"),
    ps_hiring: flag("ps_hiring"),
    has_past_context: flag("past"),
    q: text("q"),
    show_test: flag("test"),
    sort: (params.get("sort") as ListSourcingQueueSort | null) || undefined,
  };
}

const PRIMARY = ["verdict", "tier", "fit", "icp", "intent", "confidence", "band"];
// Filters behind "More filters". That row opens by itself when one of them is set.
const MORE = ["ownership", "revenue", "funding", "round_within", "region", "category", "negative", "ps_hiring", "cycle", "source", "round", "past"];

export function moreFiltersSet(params: URLSearchParams): number {
  return MORE.filter((key) => params.has(key)).length;
}

/** On a phone every filter sits behind one button, so that button counts them all. */
export function allFiltersSet(params: URLSearchParams): number {
  return PRIMARY.filter((key) => params.has(key)).length + moreFiltersSet(params);
}

import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type { ListAccountsParams, ListAccountsSort } from "@/shared/api/generated/model";

type Touched = NonNullable<ListAccountsParams["touched"]>;
const TOUCHED: Touched[] = ["never", "quiet", "recent"];

export const PAGE_SIZE = 50;
const LIST_FIELDS = ["status", "tier", "ae", "sdr", "disposition", "lane", "event", "intent", "journey", "hq", "verdict", "channel"] as const;
const YES_NO = ["true", "false"];
type ListField = (typeof LIST_FIELDS)[number];

export interface AccountListState extends Record<ListField, string[]> {
  q: string;
  mine: boolean;
  origin: "" | "marketing" | "all";
  enriched: "" | "true" | "false";
  touched: "" | Touched;
  /** The AI research has run ("true") or not yet ("false"). */
  researched: "" | "true" | "false";
  /** Still on a placeholder domain. */
  unresolved: "" | "true";
  /** Prospect count bounds, as typed. */
  pmin: string;
  pmax: string;
  /** One import's accounts. */
  batch: string;
  sort: ListAccountsSort;
  page: number;
}

export const DEFAULT_SORT: ListAccountsSort = "recent";

export const ACCOUNT_SORTS: { value: ListAccountsSort; label: string }[] = [
  { value: "recent", label: "Newest first" },
  { value: "updated", label: "Recently updated" },
  { value: "touched_asc", label: "Work next: least recently touched" },
  { value: "touched_desc", label: "Most recently touched" },
  { value: "intent_desc", label: "Strongest buying intent" },
  { value: "icp_desc", label: "Best ICP fit first" },
  { value: "name_asc", label: "Name A → Z" },
  { value: "name_desc", label: "Name Z → A" },
  { value: "unenriched_first", label: "Not enriched first" },
  { value: "enriched_first", label: "Enriched first" },
];

/** A whole number of prospects, or "" when absent or not a number. */
function wholeNumber(value: string | null): string {
  return value !== null && /^\d+$/.test(value) ? value : "";
}

function parse(params: URLSearchParams, defaultMine: boolean): AccountListState {
  const lists = Object.fromEntries(LIST_FIELDS.map((field) => [field, params.getAll(field)])) as Record<ListField, string[]>;
  const origin = params.get("origin");
  const enriched = params.get("enriched");
  const touched = params.get("touched") as Touched | null;
  const researched = params.get("researched") ?? "";
  const mine = params.get("mine");
  return {
    ...lists,
    q: params.get("q") ?? "",
    mine: mine === null ? defaultMine : mine === "1",
    origin: origin === "marketing" || origin === "all" ? origin : "",
    enriched: enriched === "true" || enriched === "false" ? enriched : "",
    touched: touched && TOUCHED.includes(touched) ? touched : "",
    researched: YES_NO.includes(researched) ? (researched as AccountListState["researched"]) : "",
    unresolved: params.get("unresolved") === "true" ? "true" : "",
    pmin: wholeNumber(params.get("pmin")),
    pmax: wholeNumber(params.get("pmax")),
    batch: params.get("batch") ?? "",
    sort: (params.get("sort") as ListAccountsSort | null) ?? DEFAULT_SORT,
    page: Math.max(0, Number(params.get("page") ?? 0) || 0),
  };
}

function serialize(state: AccountListState, defaultMine: boolean): URLSearchParams {
  const params = new URLSearchParams();
  if (state.q) params.set("q", state.q);
  if (state.mine !== defaultMine) params.set("mine", state.mine ? "1" : "0");
  if (state.origin) params.set("origin", state.origin);
  if (state.enriched) params.set("enriched", state.enriched);
  if (state.touched) params.set("touched", state.touched);
  if (state.researched) params.set("researched", state.researched);
  if (state.unresolved) params.set("unresolved", state.unresolved);
  if (state.pmin) params.set("pmin", state.pmin);
  if (state.pmax) params.set("pmax", state.pmax);
  if (state.batch) params.set("batch", state.batch);
  for (const field of LIST_FIELDS) state[field].forEach((value) => params.append(field, value));
  if (state.sort !== DEFAULT_SORT) params.set("sort", state.sort);
  if (state.page > 0) params.set("page", String(state.page));
  return params;
}

/** The query the list endpoint takes for a state: filters only, or with sort and paging. */
export function toQuery(state: AccountListState, withPaging = true): ListAccountsParams {
  const lists = Object.fromEntries(LIST_FIELDS.filter((field) => state[field].length).map((field) => [field, state[field]]));
  return {
    ...(lists as Pick<ListAccountsParams, ListField>),
    ...(state.q ? { q: state.q } : {}),
    ...(state.mine ? { mine: true } : {}),
    ...(state.origin ? { origin: state.origin } : {}),
    ...(state.enriched ? { enriched: state.enriched === "true" } : {}),
    ...(state.touched ? { touched: state.touched } : {}),
    ...(state.researched ? { researched: state.researched === "true" } : {}),
    ...(state.unresolved ? { domain_unresolved: true } : {}),
    ...(state.pmin ? { prospects_min: Number(state.pmin) } : {}),
    ...(state.pmax ? { prospects_max: Number(state.pmax) } : {}),
    ...(state.batch ? { batch_id: state.batch } : {}),
    ...(withPaging ? { sort: state.sort, limit: PAGE_SIZE, offset: state.page * PAGE_SIZE } : {}),
  };
}

/**
 * List filters, sort and page, kept in the URL so every list is a shareable
 * link. Reps start on their own accounts; anyone can switch to all of them.
 */
export function useAccountListState({ defaultMine }: { defaultMine: boolean }) {
  const [params, setParams] = useSearchParams();
  const state = useMemo(() => parse(params, defaultMine), [params, defaultMine]);

  const update = useCallback(
    (patch: Partial<AccountListState>) => {
      // Any change other than paging starts again from the first page.
      const next = { ...state, ...patch, page: patch.page ?? 0 };
      setParams(serialize(next, defaultMine), { replace: true });
    },
    [defaultMine, setParams, state],
  );

  /** Clear filters and search, keeping the My/All choice and sort. */
  const reset = useCallback(() => {
    const next = parse(new URLSearchParams(), defaultMine);
    setParams(serialize({ ...next, mine: state.mine, sort: state.sort }, defaultMine), { replace: true });
  }, [defaultMine, setParams, state.mine, state.sort]);

  const filterCount =
    LIST_FIELDS.reduce((count, field) => count + (state[field].length ? 1 : 0), 0) +
    [state.origin, state.enriched, state.touched, state.researched, state.unresolved, state.pmin || state.pmax, state.batch].filter(Boolean).length;
  const query = useMemo(() => toQuery(state), [state]);
  const filters = useMemo(() => toQuery(state, false), [state]);

  return { state, update, reset, query, filters, filterCount, hasFilters: filterCount > 0 || Boolean(state.q) };
}

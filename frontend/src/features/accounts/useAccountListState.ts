import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { drillQuery, readDrillFilter, writeDrillFilter, type DrillFilter } from "@/features/analytics/journey/drillFilter";
import { termsOf } from "@/features/prospects/searchTerms";
import type {
  ListAccountsParams,
  ListAccountsSort,
} from "@/shared/api/generated/model";
import {
  OUTREACH_FILTERS,
  SET_ASIDE_FILTERS,
  type OutreachFilter,
  type SetAside,
} from "./outreach";

type Touched = NonNullable<ListAccountsParams["touched"]>;
const TOUCHED: Touched[] = ["never", "quiet", "recent"];

export const PAGE_SIZE = 50;
const LIST_FIELDS = [
  "status",
  "tier",
  "fit",
  "ae",
  "sdr",
  "disposition",
  "event",
  "agent_intent",
  "intent",
  "journey",
  "hq",
  "channel",
  "designation",
  "industry",
] as const;
type ListField = (typeof LIST_FIELDS)[number];

export interface AccountListState extends Record<ListField, string[]> {
  q: string;
  /** Or a title with these words: Select all in the Designation filter. */
  designation_contains: string;
  /** Or an industry with these words. */
  industry_contains: string;
  /** A list of names is matched exactly (account name or domain) unless this asks for the broad word search. */
  broad: boolean;
  mine: boolean;
  origin: "" | "marketing" | "sales" | "all";
  touched: "" | Touched;
  /** Still on a placeholder domain. */
  unresolved: "" | "true";
  /** Has a live deal. */
  open_deal: "" | "true";
  /** How its campaign is going. */
  outreach: "" | OutreachFilter;
  /** Someone's said to leave it alone. */
  set_aside: "" | SetAside;
  /** The view this state started from (views.ts). */
  view: string;
  /** Prospect count bounds, as typed. */
  pmin: string;
  pmax: string;
  /** One import's accounts. */
  batch: string;
  sort: ListAccountsSort;
  page: number;
  /** The accounts behind a figure on My numbers, from its link. */
  drill: DrillFilter | null;
}

export const DEFAULT_SORT: ListAccountsSort = "recent";

export const ACCOUNT_SORTS: { value: ListAccountsSort; label: string }[] = [
  { value: "recent", label: "Newest first" },
  { value: "updated", label: "Recently updated" },
  { value: "late_desc", label: "Most late first" },
  { value: "touched_asc", label: "Work next: least recently touched" },
  { value: "touched_desc", label: "Most recently touched" },
  { value: "intent_desc", label: "Highest intent first" },
  { value: "icp_desc", label: "Best ICP fit first" },
  { value: "name_asc", label: "Name A → Z" },
  { value: "name_desc", label: "Name Z → A" },
];

/** A saved link can still name a sort that's gone, such as "Not enriched first". */
function sortFrom(value: string | null): ListAccountsSort {
  return (
    ACCOUNT_SORTS.find((sort) => sort.value === value)?.value ?? DEFAULT_SORT
  );
}

/** A whole number of prospects, or "" when absent or not a number. */
function wholeNumber(value: string | null): string {
  return value !== null && /^\d+$/.test(value) ? value : "";
}

function parse(
  params: URLSearchParams,
  defaultMine: boolean,
): AccountListState {
  const lists = Object.fromEntries(
    LIST_FIELDS.map((field) => [field, params.getAll(field)]),
  ) as Record<ListField, string[]>;
  const origin = params.get("origin");
  const touched = params.get("touched") as Touched | null;
  const mine = params.get("mine");
  return {
    ...lists,
    q: params.get("q") ?? "",
    designation_contains: params.get("dq") ?? "",
    industry_contains: params.get("iq") ?? "",
    broad: params.get("broad") === "1",
    mine: mine === null ? defaultMine : mine === "1",
    origin:
      origin === "marketing" || origin === "sales" || origin === "all"
        ? origin
        : "",
    touched: touched && TOUCHED.includes(touched) ? touched : "",
    unresolved: params.get("unresolved") === "true" ? "true" : "",
    open_deal: params.get("open_deal") === "true" ? "true" : "",
    outreach:
      OUTREACH_FILTERS.find((filter) => filter.value === params.get("outreach"))
        ?.value ?? "",
    set_aside:
      SET_ASIDE_FILTERS.find(
        (filter) => filter.value === params.get("set_aside"),
      )?.value ?? "",
    view: params.get("view") ?? "",
    pmin: wholeNumber(params.get("pmin")),
    pmax: wholeNumber(params.get("pmax")),
    batch: params.get("batch") ?? "",
    sort: sortFrom(params.get("sort")),
    page: Math.max(0, Number(params.get("page") ?? 0) || 0),
    drill: readDrillFilter(params),
  };
}

function serialize(
  state: AccountListState,
  defaultMine: boolean,
): URLSearchParams {
  const params = new URLSearchParams();
  if (state.q) params.set("q", state.q);
  if (state.designation_contains) params.set("dq", state.designation_contains);
  if (state.industry_contains) params.set("iq", state.industry_contains);
  if (state.broad) params.set("broad", "1");
  if (state.mine !== defaultMine) params.set("mine", state.mine ? "1" : "0");
  if (state.origin) params.set("origin", state.origin);
  if (state.touched) params.set("touched", state.touched);
  if (state.unresolved) params.set("unresolved", state.unresolved);
  if (state.open_deal) params.set("open_deal", state.open_deal);
  if (state.outreach) params.set("outreach", state.outreach);
  if (state.set_aside) params.set("set_aside", state.set_aside);
  if (state.view) params.set("view", state.view);
  if (state.pmin) params.set("pmin", state.pmin);
  if (state.pmax) params.set("pmax", state.pmax);
  if (state.batch) params.set("batch", state.batch);
  for (const field of LIST_FIELDS)
    state[field].forEach((value) => params.append(field, value));
  if (state.sort !== DEFAULT_SORT) params.set("sort", state.sort);
  if (state.page > 0) params.set("page", String(state.page));
  return writeDrillFilter(params, state.drill);
}

/** No filters at all: what a view is applied to when working out its count. */
export function blankListState(): AccountListState {
  return parse(new URLSearchParams(), false);
}

/** What a saved view keeps: everything but the search, which view it's on, and the page. */
export type AccountFilters = Omit<AccountListState, "q" | "view" | "page" | "drill">;

export function filtersOf(state: AccountListState): AccountFilters {
  const { q: _q, view: _view, page: _page, drill: _drill, ...filters } = state;
  return filters;
}

/** Every filter off, for applying a saved view on a clean slate. */
export function noFilters(): AccountFilters {
  return filtersOf(blankListState());
}

/** The query the list endpoint takes for a state: filters only, or with sort and paging. */
export function toQuery(
  state: AccountListState,
  withPaging = true,
): ListAccountsParams {
  const lists = Object.fromEntries(
    LIST_FIELDS.filter((field) => state[field].length).map((field) => [
      field,
      state[field],
    ]),
  );
  return {
    ...(lists as Pick<ListAccountsParams, ListField>),
    ...(state.q ? { q: state.q } : {}),
    ...(state.designation_contains ? { designation_contains: state.designation_contains } : {}),
    ...(state.industry_contains ? { industry_contains: state.industry_contains } : {}),
    ...(state.q && !state.broad && termsOf(state.q).length >= 2
      ? { exact: true }
      : {}),
    ...(state.mine ? { mine: true } : {}),
    ...(state.origin ? { origin: state.origin } : {}),
    ...(state.touched ? { touched: state.touched } : {}),
    ...(state.unresolved ? { domain_unresolved: true } : {}),
    ...(state.open_deal ? { open_deal: true } : {}),
    ...(state.outreach ? { outreach: state.outreach } : {}),
    ...(state.set_aside ? { set_aside: state.set_aside } : {}),
    ...(state.pmin ? { prospects_min: Number(state.pmin) } : {}),
    ...(state.pmax ? { prospects_max: Number(state.pmax) } : {}),
    ...(state.batch ? { batch_id: state.batch } : {}),
    ...drillQuery(state.drill),
    ...(withPaging
      ? { sort: state.sort, limit: PAGE_SIZE, offset: state.page * PAGE_SIZE }
      : {}),
  };
}

/** The parameters that start with a prefix, without it. */
export function scopedTo(params: URLSearchParams, prefix: string): URLSearchParams {
  const own = new URLSearchParams();
  params.forEach((value, key) => {
    if (key.startsWith(prefix)) own.append(key.slice(prefix.length), value);
  });
  return own;
}

/** The URL with its prefixed parameters replaced by these, every other parameter left alone. */
export function mergedInto(current: URLSearchParams, own: URLSearchParams, prefix: string): URLSearchParams {
  const next = new URLSearchParams();
  current.forEach((value, key) => {
    if (!key.startsWith(prefix)) next.append(key, value);
  });
  own.forEach((value, key) => next.append(`${prefix}${key}`, value));
  return next;
}

/**
 * List filters, sort and page, kept in the URL so every list is a shareable
 * link. Reps start on their own accounts; anyone can switch to all of them.
 */
export function useAccountListState({ defaultMine, prefix }: { defaultMine: boolean; prefix?: string }) {
  const [raw, setRaw] = useSearchParams();
  // Inside Prospects the accounts' filters live under a prefix (a_status=...), so they never clash with the prospects' own.
  const params = useMemo(() => (prefix ? scopedTo(raw, prefix) : raw), [raw, prefix]);
  const setParams = useCallback(
    (next: URLSearchParams, options: { replace: boolean }) => setRaw((current) => (prefix ? mergedInto(current, next, prefix) : next), options),
    [prefix, setRaw],
  );
  const state = useMemo(
    () => parse(params, defaultMine),
    [params, defaultMine],
  );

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
    setParams(
      serialize({ ...next, mine: state.mine, sort: state.sort }, defaultMine),
      { replace: true },
    );
  }, [defaultMine, setParams, state.mine, state.sort]);

  const filterCount =
    LIST_FIELDS.reduce(
      (count, field) => count + (state[field].length ? 1 : 0),
      0,
    ) +
    [
      state.origin,
      state.touched,
      state.unresolved,
      state.outreach,
      state.set_aside,
      state.pmin || state.pmax,
      state.batch,
      state.designation_contains,
      state.industry_contains,
    ].filter(Boolean).length;
  const query = useMemo(() => toQuery(state), [state]);
  const filters = useMemo(() => toQuery(state, false), [state]);

  return {
    state,
    update,
    reset,
    query,
    filters,
    filterCount,
    hasFilters: filterCount > 0 || Boolean(state.q || state.drill),
  };
}

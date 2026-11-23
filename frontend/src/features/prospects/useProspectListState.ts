import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type {
  ListProspectsParams,
  ListProspectsSort,
} from "@/shared/api/generated/model";
import { drillQuery, readDrillFilter, writeDrillFilter, type DrillFilter } from "@/features/analytics/journey/drillFilter";
import { ASSIGNED_WINDOWS, type AssignedWindow } from "@/features/accounts/assigned";
import { termsOf } from "./searchTerms";

export const PAGE_SIZE = 50;
const LIST_FIELDS = [
  "status",
  "account_status",
  "account_motion",
  "role",
  "prospect_status",
  "sequence",
  "call",
  "linkedin",
  "email",
  "event",
  "zone",
  "ae",
  "sdr",
  "owner",
  "channel",
  "tag",
] as const;
type ListField = (typeof LIST_FIELDS)[number];

export type ProspectSort = ListProspectsSort;

const FOLLOWUPS = ["today", "overdue", "week"] as const;
const CALLS = ["never", "not_since_sdr", "3plus"] as const;
const ORIGINS = ["marketing", "all"] as const;

export interface ProspectListState extends Record<ListField, string[]> {
  q: string;
  /** Or a title with these words: Select all in the Designation filter. */
  designation_contains: string;
  /** A list of names is matched exactly (account name or domain, full name, email) unless this asks for the broad word search. */
  broad: boolean;
  mine: boolean;
  origin: "" | (typeof ORIGINS)[number];
  followup: "" | (typeof FOLLOWUPS)[number];
  /** Given to their current AE or SDR in the last 7, 30 or 90 days (in Partnerships, to their company's partner AE or SDR). */
  assigned: "" | AssignedWindow;
  calls: "" | (typeof CALLS)[number];
  meetings: boolean;
  /** Has a phone, or doesn't. */
  phone: "" | "has" | "missing";
  /** Missing an email, LinkedIn or title. */
  needs_data: boolean;
  /** In a sequence right now. */
  campaign: "" | "in";
  /** On a live deal someone is working. */
  open_deal: boolean;
  /** Their title says CEO or Chief Executive. */
  ceo: boolean;
  /** A weekday, 08:00 to 17:30 where they are. */
  working_now: boolean;
  /** The view this state started from (views.ts). */
  view: string;
  sort: ProspectSort;
  page: number;
  /** The people behind a figure on My numbers, from its link. */
  drill: DrillFilter | null;
}

export const DEFAULT_SORT: ProspectSort = "recent";

export const PROSPECT_SORTS: { value: ProspectSort; label: string }[] = [
  { value: "touched_asc", label: "Work next: least recently touched" },
  { value: "touched", label: "Recently touched" },
  { value: "recent", label: "Newest first" },
  { value: "followup", label: "Follow-up due first" },
  { value: "assigned_desc", label: "Recently assigned first" },
  { value: "name_asc", label: "Name A → Z" },
  { value: "name_desc", label: "Name Z → A" },
  { value: "company_asc", label: "Account A → Z" },
  { value: "company_desc", label: "Account Z → A" },
];
// Follow-ups "due today" are whole days where the rep is.
const TIME_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

function oneOf<T extends string>(
  value: string | null,
  allowed: readonly T[],
): T | "" {
  return allowed.includes(value as T) ? (value as T) : "";
}

function parse(
  params: URLSearchParams,
  defaultMine: boolean,
): ProspectListState {
  const lists = Object.fromEntries(
    LIST_FIELDS.map((field) => [field, params.getAll(field)]),
  ) as Record<ListField, string[]>;
  const mine = params.get("mine");
  return {
    ...lists,
    q: params.get("q") ?? "",
    designation_contains: params.get("dq") ?? "",
    broad: params.get("broad") === "1",
    mine: mine === null ? defaultMine : mine === "1",
    origin: oneOf(params.get("origin"), ORIGINS),
    followup: oneOf(params.get("followup"), FOLLOWUPS),
    assigned: oneOf(params.get("assigned"), ASSIGNED_WINDOWS),
    calls: oneOf(params.get("calls"), CALLS),
    meetings: params.get("meetings") === "1",
    phone: oneOf(params.get("phone"), ["has", "missing"] as const),
    needs_data: params.get("needs_data") === "1",
    campaign: oneOf(params.get("campaign"), ["in"] as const),
    open_deal: params.get("open_deal") === "1",
    ceo: params.get("ceo") === "1",
    working_now: params.get("working_now") === "1",
    view: params.get("view") ?? "",
    sort: (params.get("sort") as ProspectSort | null) ?? DEFAULT_SORT,
    page: Math.max(0, Number(params.get("page") ?? 0) || 0),
    drill: readDrillFilter(params),
  };
}

function serialize(
  state: ProspectListState,
  defaultMine: boolean,
): URLSearchParams {
  const params = new URLSearchParams();
  if (state.q) params.set("q", state.q);
  if (state.designation_contains) params.set("dq", state.designation_contains);
  if (state.mine !== defaultMine) params.set("mine", state.mine ? "1" : "0");
  for (const key of ["origin", "followup", "calls", "assigned"] as const)
    if (state[key]) params.set(key, state[key]);
  if (state.meetings) params.set("meetings", "1");
  if (state.phone) params.set("phone", state.phone);
  if (state.needs_data) params.set("needs_data", "1");
  if (state.campaign) params.set("campaign", state.campaign);
  if (state.open_deal) params.set("open_deal", "1");
  if (state.ceo) params.set("ceo", "1");
  if (state.working_now) params.set("working_now", "1");
  if (state.broad) params.set("broad", "1");
  if (state.view) params.set("view", state.view);
  for (const field of LIST_FIELDS)
    state[field].forEach((value) => params.append(field, value));
  if (state.sort !== DEFAULT_SORT) params.set("sort", state.sort);
  if (state.page > 0) params.set("page", String(state.page));
  return writeDrillFilter(params, state.drill);
}

/** The query the list endpoint takes for a state: filters only, or with sort and paging. */
export function toQuery(
  state: ProspectListState,
  withPaging = true,
): ListProspectsParams {
  const lists = Object.fromEntries(
    LIST_FIELDS.filter((field) => state[field].length).map((field) => [
      field,
      state[field],
    ]),
  );
  return {
    ...lists,
    ...(state.q ? { q: state.q } : {}),
    ...(state.designation_contains ? { designation_contains: state.designation_contains } : {}),
    ...(state.q && !state.broad && termsOf(state.q).length >= 2
      ? { exact: true }
      : {}),
    ...(state.mine ? { mine: true } : {}),
    ...(state.origin ? { origin: state.origin } : {}),
    ...(state.followup ? { followup: state.followup } : {}),
    ...(state.assigned ? { assigned_within: Number(state.assigned) as ListProspectsParams["assigned_within"] } : {}),
    ...(state.calls ? { calls: state.calls } : {}),
    ...(state.meetings ? { meetings_booked: true } : {}),
    ...(state.phone ? { phone: state.phone } : {}),
    ...(state.needs_data ? { needs_data: true } : {}),
    ...(state.campaign ? { campaign: state.campaign } : {}),
    ...(state.open_deal ? { open_deal: true } : {}),
    ...(state.ceo ? { ceo: true } : {}),
    ...(state.working_now ? { working_now: true } : {}),
    ...drillQuery(state.drill),
    tz: TIME_ZONE,
    ...(withPaging
      ? { sort: state.sort, limit: PAGE_SIZE, offset: state.page * PAGE_SIZE }
      : {}),
  };
}

/** No filters at all: what a view is applied to when working out its count. */
export function blankListState(): ProspectListState {
  return parse(new URLSearchParams(), false);
}

export type ProspectFilters = Omit<ProspectListState, "q" | "view" | "page" | "drill">;

/** What a saved view keeps: every filter, Mine or All, and the sort. */
export function filtersOf(state: ProspectListState): ProspectFilters {
  const { q: _q, view: _view, page: _page, drill: _drill, ...filters } = state;
  return filters;
}

/** Every filter off, for applying a saved view on a clean slate. */
export function noFilters(): ProspectFilters {
  return filtersOf(blankListState());
}

/**
 * Filters, sort and page, kept in the URL so every list is a shareable link
 * and Back from a prospect returns to the same view. Reps start on their own
 * prospects; anyone can switch to the whole team's.
 */
export function useProspectListState({
  defaultMine,
}: {
  defaultMine: boolean;
}) {
  const [params, setParams] = useSearchParams();
  const state = useMemo(
    () => parse(params, defaultMine),
    [params, defaultMine],
  );

  const update = useCallback(
    (patch: Partial<ProspectListState>) => {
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
      state.followup,
      state.assigned,
      state.calls,
      state.phone,
      state.campaign,
    ].filter(Boolean).length +
    (state.meetings ? 1 : 0) +
    (state.open_deal ? 1 : 0) +
    (state.ceo ? 1 : 0) +
    (state.working_now ? 1 : 0) +
    (state.designation_contains ? 1 : 0);
  const query = useMemo(() => toQuery(state), [state]);
  const filters = useMemo(() => toQuery(state, false), [state]);

  return {
    state,
    update,
    reset,
    query,
    filters,
    hasFilters: filterCount > 0 || Boolean(state.q || state.drill),
  };
}

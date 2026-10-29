import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type { ListProspectsParams, ListProspectsSort } from "@/shared/api/generated/model";

export const PAGE_SIZE = 50;
const LIST_FIELDS = ["status", "account_status", "persona", "sequence", "call", "linkedin", "email", "event", "ae", "sdr", "channel"] as const;
type ListField = (typeof LIST_FIELDS)[number];

/** Filters behind "More filters"; that row opens by itself when one of them is set. */
export const SECONDARY_FIELDS: ListField[] = ["account_status", "sequence", "linkedin", "email", "event", "channel"];

const FOLLOWUPS = ["today", "overdue", "week"] as const;
const CALLS = ["never", "3plus"] as const;
const ORIGINS = ["marketing", "all"] as const;

export interface ProspectListState extends Record<ListField, string[]> {
  q: string;
  mine: boolean;
  origin: "" | (typeof ORIGINS)[number];
  followup: "" | (typeof FOLLOWUPS)[number];
  calls: "" | (typeof CALLS)[number];
  meetings: boolean;
  opened: boolean;
  sort: ListProspectsSort;
  page: number;
}

export const DEFAULT_SORT: ListProspectsSort = "recent";

export const PROSPECT_SORTS: { value: ListProspectsSort; label: string }[] = [
  { value: "recent", label: "Newest first" },
  { value: "followup", label: "Follow-up due first" },
  { value: "touched", label: "Recently touched" },
  { value: "name_asc", label: "Name A → Z" },
  { value: "name_desc", label: "Name Z → A" },
  { value: "company_asc", label: "Account A → Z" },
  { value: "company_desc", label: "Account Z → A" },
];
// Follow-ups "due today" are whole days where the rep is.
const TIME_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

function oneOf<T extends string>(value: string | null, allowed: readonly T[]): T | "" {
  return allowed.includes(value as T) ? (value as T) : "";
}

function parse(params: URLSearchParams, defaultMine: boolean): ProspectListState {
  const lists = Object.fromEntries(LIST_FIELDS.map((field) => [field, params.getAll(field)])) as Record<ListField, string[]>;
  const mine = params.get("mine");
  return {
    ...lists,
    q: params.get("q") ?? "",
    mine: mine === null ? defaultMine : mine === "1",
    origin: oneOf(params.get("origin"), ORIGINS),
    followup: oneOf(params.get("followup"), FOLLOWUPS),
    calls: oneOf(params.get("calls"), CALLS),
    meetings: params.get("meetings") === "1",
    opened: params.get("opened") === "1",
    sort: (params.get("sort") as ListProspectsSort | null) ?? DEFAULT_SORT,
    page: Math.max(0, Number(params.get("page") ?? 0) || 0),
  };
}

function serialize(state: ProspectListState, defaultMine: boolean): URLSearchParams {
  const params = new URLSearchParams();
  if (state.q) params.set("q", state.q);
  if (state.mine !== defaultMine) params.set("mine", state.mine ? "1" : "0");
  for (const key of ["origin", "followup", "calls"] as const) if (state[key]) params.set(key, state[key]);
  if (state.meetings) params.set("meetings", "1");
  if (state.opened) params.set("opened", "1");
  for (const field of LIST_FIELDS) state[field].forEach((value) => params.append(field, value));
  if (state.sort !== DEFAULT_SORT) params.set("sort", state.sort);
  if (state.page > 0) params.set("page", String(state.page));
  return params;
}

/** The query the list endpoint takes for a state: filters only, or with sort and paging. */
export function toQuery(state: ProspectListState, withPaging = true): ListProspectsParams {
  const lists = Object.fromEntries(LIST_FIELDS.filter((field) => state[field].length).map((field) => [field, state[field]]));
  return {
    ...lists,
    ...(state.q ? { q: state.q } : {}),
    ...(state.mine ? { mine: true } : {}),
    ...(state.origin ? { origin: state.origin } : {}),
    ...(state.followup ? { followup: state.followup } : {}),
    ...(state.calls ? { calls: state.calls } : {}),
    ...(state.meetings ? { meetings_booked: true } : {}),
    ...(state.opened ? { emails_opened: true } : {}),
    tz: TIME_ZONE,
    ...(withPaging ? { sort: state.sort, limit: PAGE_SIZE, offset: state.page * PAGE_SIZE } : {}),
  };
}

export function secondaryCount(state: ProspectListState): number {
  return SECONDARY_FIELDS.filter((field) => state[field].length).length + (state.calls ? 1 : 0) + (state.origin ? 1 : 0);
}

/**
 * Filters, sort and page, kept in the URL so every list is a shareable link
 * and Back from a prospect returns to the same view. Reps start on their own
 * prospects; anyone can switch to the whole team's.
 */
export function useProspectListState({ defaultMine }: { defaultMine: boolean }) {
  const [params, setParams] = useSearchParams();
  const state = useMemo(() => parse(params, defaultMine), [params, defaultMine]);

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
    setParams(serialize({ ...next, mine: state.mine, sort: state.sort }, defaultMine), { replace: true });
  }, [defaultMine, setParams, state.mine, state.sort]);

  const filterCount =
    LIST_FIELDS.reduce((count, field) => count + (state[field].length ? 1 : 0), 0) +
    [state.origin, state.followup, state.calls].filter(Boolean).length +
    [state.meetings, state.opened].filter(Boolean).length;
  const query = useMemo(() => toQuery(state), [state]);
  const filters = useMemo(() => toQuery(state, false), [state]);

  return { state, update, reset, query, filters, hasFilters: filterCount > 0 || Boolean(state.q) };
}

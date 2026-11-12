import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { drillQuery, readDrillFilter, writeDrillFilter, type DrillFilter } from "@/features/analytics/journey/drillFilter";
import { planQuery, readPlanFilter, writePlanFilter, type PlanFilter } from "@/features/plan/planFilter";
import type { ListDealsParams } from "@/shared/api/generated/model";

const LIST_FIELDS = ["stage", "owner", "sdr", "geography", "tag", "source", "marketing", "event", "priority", "close", "next_step", "activity", "engagement", "contacts", "partner_type", "platform", "tier"] as const;
type ListField = (typeof LIST_FIELDS)[number];
const TOGGLES = ["committed", "close_passed", "needs_attention", "stalled", "high_intent", "name_mismatch", "meddpicc_pending", "waiting_on_head_of_sales"] as const;
type Toggle = (typeof TOGGLES)[number];

/** Filters behind "More filters"; that row opens by itself when one of them is set. */
export const SECONDARY_FIELDS: ListField[] = ["sdr", "geography", "source", "marketing", "event", "tag", "next_step", "activity", "contacts"];
/** Partnerships only (the toolbar shows them in that workspace): the partner's tags on its account. */
export const PARTNER_FIELDS: ListField[] = ["partner_type", "platform", "tier"];

export type DealView = "board" | "table";
export type DealSort = "stage" | "close" | "value" | "age" | "updated" | "name";

export const DEAL_SORTS: { value: DealSort; label: string }[] = [
  { value: "stage", label: "Pipeline order" },
  { value: "close", label: "Date of meeting, soonest first" },
  { value: "value", label: "Largest value first" },
  { value: "age", label: "Longest in stage first" },
  { value: "updated", label: "Recently updated" },
  { value: "name", label: "Name A → Z" },
];

export interface DealListState extends Record<ListField, string[]>, Record<Toggle, boolean> {
  view: DealView;
  q: string;
  mine: boolean;
  close_month: string;
  sort: DealSort;
  /** The deals behind a Quota figure, from its link. */
  plan: PlanFilter | null;
  /** The deals behind a figure on My numbers, from its link. */
  drill: DrillFilter | null;
}

const TIME_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;
const SORTS = new Set(DEAL_SORTS.map((sort) => sort.value));

function flag(params: URLSearchParams, key: string): boolean {
  const value = params.get(key);
  return value === "1" || value === "true";
}

function parse(params: URLSearchParams, defaultMine: boolean): DealListState {
  const lists = Object.fromEntries(LIST_FIELDS.map((field) => [field, params.getAll(field)])) as Record<ListField, string[]>;
  // Links into the classic Pipeline (reports, notifications) keep working here.
  lists.owner = [...lists.owner, ...params.getAll("assignee")];
  if (flag(params, "overdue")) lists.close = [...lists.close, "overdue"];
  if (flag(params, "missing_close_date")) lists.close = [...lists.close, "missing"];
  const mine = params.get("mine");
  const sort = params.get("sort") as DealSort | null;
  return {
    ...lists,
    committed: flag(params, "committed"),
    close_passed: flag(params, "close_passed"),
    needs_attention: flag(params, "needs_attention"),
    stalled: flag(params, "stalled"),
    high_intent: flag(params, "high_intent"),
    name_mismatch: flag(params, "name_mismatch"),
    meddpicc_pending: flag(params, "meddpicc_pending"),
    waiting_on_head_of_sales: flag(params, "waiting_on_head_of_sales"),
    view: params.get("view") === "table" ? "table" : "board",
    q: params.get("q") ?? "",
    mine: mine === null ? defaultMine : mine === "1",
    close_month: params.get("close_month") ?? "",
    sort: sort && SORTS.has(sort) ? sort : "stage",
    plan: readPlanFilter(params),
    drill: readDrillFilter(params),
  };
}

function serialize(state: DealListState, defaultMine: boolean): URLSearchParams {
  const params = new URLSearchParams();
  if (state.view !== "board") params.set("view", state.view);
  if (state.q) params.set("q", state.q);
  if (state.mine !== defaultMine) params.set("mine", state.mine ? "1" : "0");
  for (const field of LIST_FIELDS) [...new Set(state[field])].forEach((value) => params.append(field, value));
  for (const toggle of TOGGLES) if (state[toggle]) params.set(toggle, "1");
  if (state.close_month) params.set("close_month", state.close_month);
  if (state.sort !== "stage") params.set("sort", state.sort);
  return writeDrillFilter(writePlanFilter(params, state.plan), state.drill);
}

export function toQuery(state: DealListState): ListDealsParams {
  const lists = Object.fromEntries(LIST_FIELDS.filter((field) => state[field].length).map((field) => [field, [...new Set(state[field])]]));
  return {
    ...lists,
    ...(state.q ? { q: state.q } : {}),
    ...(state.mine ? { mine: true } : {}),
    ...(state.close_month ? { close_month: state.close_month } : {}),
    ...planQuery(state.plan),
    ...drillQuery(state.drill),
    ...Object.fromEntries(TOGGLES.filter((toggle) => state[toggle]).map((toggle) => [toggle, true])),
    tz: TIME_ZONE,
  };
}

/** The parts of the state a saved view keeps: the filters, My/All and the sort, not the search or board/table. */
export type DealFilters = Omit<DealListState, "view" | "q" | "plan" | "drill">;

export function filtersOf(state: DealListState): DealFilters {
  const { view: _view, q: _q, plan: _plan, drill: _drill, ...filters } = state;
  return filters;
}

/** Every filter off, for applying a view on a clean slate. */
export function noFilters(): Partial<DealListState> {
  return {
    ...(Object.fromEntries(LIST_FIELDS.map((field): [ListField, string[]] => [field, []])) as Record<ListField, string[]>),
    ...(Object.fromEntries(TOGGLES.map((toggle) => [toggle, false])) as Record<Toggle, boolean>),
    close_month: "",
    plan: null,
    drill: null,
  };
}

export function secondaryCount(state: DealListState): number {
  return SECONDARY_FIELDS.filter((field) => state[field].length).length + (state.name_mismatch ? 1 : 0);
}

/**
 * Filters, view and sort in the URL, so a filtered pipeline is a link to share
 * and Back from a deal returns to the same view. AEs and SDRs start on their
 * own deals; anyone can switch to the whole team's.
 */
export function useDealListState({ defaultMine }: { defaultMine: boolean }) {
  const [params, setParams] = useSearchParams();
  const state = useMemo(() => parse(params, defaultMine), [params, defaultMine]);

  // A deal open in the side panel stays open while the filters change.
  const keepOpenDeal = useCallback(
    (next: URLSearchParams) => {
      const open = params.get("deal");
      if (open) next.set("deal", open);
      return next;
    },
    [params],
  );

  const update = useCallback(
    (patch: Partial<DealListState>) => setParams(keepOpenDeal(serialize({ ...state, ...patch }, defaultMine)), { replace: true }),
    [defaultMine, keepOpenDeal, setParams, state],
  );

  /** Clear filters and search, keeping the view, My/All and sort. */
  const reset = useCallback(() => {
    const next = parse(new URLSearchParams(), defaultMine);
    setParams(keepOpenDeal(serialize({ ...next, view: state.view, mine: state.mine, sort: state.sort }, defaultMine)), { replace: true });
  }, [defaultMine, keepOpenDeal, setParams, state.mine, state.sort, state.view]);

  const hasFilters =
    Boolean(state.q || state.close_month || state.plan || state.drill) || LIST_FIELDS.some((field) => state[field].length > 0) || TOGGLES.some((toggle) => state[toggle]);
  const query = useMemo(() => toQuery(state), [state]);

  return { state, update, reset, query, hasFilters };
}

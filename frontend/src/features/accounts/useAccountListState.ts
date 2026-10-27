import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type { ListAccountsParams, ListAccountsSort } from "@/shared/api/generated/model";

export const PAGE_SIZE = 50;
const LIST_FIELDS = ["status", "tier", "ae", "sdr", "disposition", "lane", "event"] as const;
type ListField = (typeof LIST_FIELDS)[number];

export interface AccountListState extends Record<ListField, string[]> {
  q: string;
  mine: boolean;
  sort: ListAccountsSort;
  page: number;
}

const DEFAULT_SORT: ListAccountsSort = "recent";

function parse(params: URLSearchParams): AccountListState {
  const lists = Object.fromEntries(LIST_FIELDS.map((field) => [field, params.getAll(field)])) as Record<
    ListField,
    string[]
  >;
  return {
    ...lists,
    q: params.get("q") ?? "",
    mine: params.get("mine") === "1",
    sort: (params.get("sort") as ListAccountsSort | null) ?? DEFAULT_SORT,
    page: Math.max(0, Number(params.get("page") ?? 0) || 0),
  };
}

function serialize(state: AccountListState): URLSearchParams {
  const params = new URLSearchParams();
  if (state.q) params.set("q", state.q);
  if (state.mine) params.set("mine", "1");
  for (const field of LIST_FIELDS) state[field].forEach((value) => params.append(field, value));
  if (state.sort !== DEFAULT_SORT) params.set("sort", state.sort);
  if (state.page > 0) params.set("page", String(state.page));
  return params;
}

/** List filters, sort and page, kept in the URL so every view is a shareable link. */
export function useAccountListState() {
  const [params, setParams] = useSearchParams();
  const state = useMemo(() => parse(params), [params]);

  const update = useCallback(
    (patch: Partial<AccountListState>) => {
      // Any change other than paging starts again from the first page.
      const next = { ...state, ...patch, page: patch.page ?? 0 };
      setParams(serialize(next), { replace: true });
    },
    [setParams, state],
  );

  const reset = useCallback(() => setParams(new URLSearchParams(), { replace: true }), [setParams]);

  const filterCount = LIST_FIELDS.reduce((count, field) => count + (state[field].length ? 1 : 0), 0);

  const query: ListAccountsParams = useMemo(() => {
    const lists = Object.fromEntries(
      LIST_FIELDS.filter((field) => state[field].length).map((field) => [field, state[field]]),
    );
    return {
      ...lists,
      ...(state.q ? { q: state.q } : {}),
      ...(state.mine ? { mine: true } : {}),
      sort: state.sort,
      limit: PAGE_SIZE,
      offset: state.page * PAGE_SIZE,
    };
  }, [state]);

  return { state, update, reset, query, filterCount, hasFilters: filterCount > 0 || Boolean(state.q) || state.mine };
}

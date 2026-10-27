import { useState } from "react";

import type { RowSelection } from "@/shared/ui";

type Selected<Row> = { kind: "rows"; rows: Map<string, Row> } | { kind: "all" };

const FETCH_PAGE = 200;
export const MAX_MATCHING = 5000;

/** Every row of a paged list endpoint, page by page (up to MAX_MATCHING). */
export async function fetchAllPages<Row>(fetchPage: (limit: number, offset: number) => Promise<{ items: Row[]; total: number }>): Promise<Row[]> {
  const rows: Row[] = [];
  for (let offset = 0; offset < MAX_MATCHING; offset += FETCH_PAGE) {
    const page = await fetchPage(FETCH_PAGE, offset);
    rows.push(...page.items);
    if (rows.length >= page.total || page.items.length < FETCH_PAGE) break;
  }
  return rows;
}

export interface Selection<Row> {
  tableSelection: RowSelection;
  count: number;
  isAll: boolean;
  /** Offer "select all matching" once the whole page is picked and there's more. */
  canSelectAll: boolean;
  selectAll: () => void;
  clear: () => void;
  /** The selected rows, fetching the full result for "all matching". */
  resolve: () => Promise<Row[]>;
}

/**
 * Rows picked across pages, or "all matching the filters" (the whole result,
 * not just this page). A change of filters clears it.
 */
export function useRowSelection<Row extends { id: string }, Filters>(
  pageRows: Row[] | undefined,
  total: number,
  filters: Filters,
  fetchMatching: (filters: Filters) => Promise<Row[]>,
): Selection<Row> {
  const filterKey = JSON.stringify(filters);
  const none: Selected<Row> = { kind: "rows", rows: new Map() };
  const [state, setState] = useState<{ key: string; selected: Selected<Row> }>({ key: filterKey, selected: none });
  const selected = state.key === filterKey ? state.selected : none;
  const set = (next: Selected<Row>) => setState({ key: filterKey, selected: next });

  const pageIds = (pageRows ?? []).map((row) => row.id);
  const tableSelection: RowSelection = {
    selected: selected.kind === "all" ? new Set(pageIds) : new Set(selected.rows.keys()),
    onChange: (ids) => {
      const rows = new Map(selected.kind === "rows" ? selected.rows : []);
      for (const row of pageRows ?? []) {
        if (ids.has(row.id)) rows.set(row.id, row);
        else rows.delete(row.id);
      }
      set({ kind: "rows", rows });
    },
  };

  const count = selected.kind === "all" ? total : selected.rows.size;
  const wholePageSelected = selected.kind === "rows" && pageIds.length > 0 && pageIds.every((id) => selected.rows.has(id));

  return {
    tableSelection,
    count,
    isAll: selected.kind === "all",
    canSelectAll: wholePageSelected && total > pageIds.length,
    selectAll: () => set({ kind: "all" }),
    clear: () => set(none),
    resolve: async (): Promise<Row[]> => (selected.kind === "all" ? fetchMatching(filters) : [...selected.rows.values()]),
  };
}

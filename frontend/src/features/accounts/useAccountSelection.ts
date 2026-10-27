import { useState } from "react";

import { listAccounts } from "@/shared/api/generated/accounts/accounts";
import type { AccountListItem, ListAccountsParams } from "@/shared/api/generated/model";
import type { RowSelection } from "@/shared/ui";

type Selected = { kind: "rows"; rows: Map<string, AccountListItem> } | { kind: "all" };

const NONE: Selected = { kind: "rows", rows: new Map() };
const FETCH_PAGE = 200;
export const MAX_MATCHING = 5000;

/** Every account matching the filters, fetched page by page (up to MAX_MATCHING). */
export async function fetchMatching(filters: ListAccountsParams): Promise<AccountListItem[]> {
  const rows: AccountListItem[] = [];
  for (let offset = 0; offset < MAX_MATCHING; offset += FETCH_PAGE) {
    const page = await listAccounts({ ...filters, limit: FETCH_PAGE, offset });
    rows.push(...page.items);
    if (rows.length >= page.total || page.items.length < FETCH_PAGE) break;
  }
  return rows;
}

/**
 * Rows picked across pages, or "all matching the filters" (the whole result,
 * not just this page). A change of filters clears it.
 */
export function useAccountSelection(pageRows: AccountListItem[] | undefined, total: number, filters: ListAccountsParams) {
  const filterKey = JSON.stringify(filters);
  const [state, setState] = useState<{ key: string; selected: Selected }>({ key: filterKey, selected: NONE });
  const selected = state.key === filterKey ? state.selected : NONE;
  const set = (next: Selected) => setState({ key: filterKey, selected: next });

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
    /** Offer "select all matching" once the whole page is picked and there's more. */
    canSelectAll: wholePageSelected && total > pageIds.length,
    selectAll: () => set({ kind: "all" }),
    clear: () => set(NONE),
    /** The selected accounts' rows, fetching the full result for "all matching". */
    resolve: async (): Promise<AccountListItem[]> => (selected.kind === "all" ? fetchMatching(filters) : [...selected.rows.values()]),
  };
}

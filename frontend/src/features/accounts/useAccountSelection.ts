import { listAccounts } from "@/shared/api/generated/accounts/accounts";
import type { AccountListItem, ListAccountsParams } from "@/shared/api/generated/model";
import { fetchAllPages, useRowSelection } from "@/shared/lib/useRowSelection";

/** Every account matching the filters, fetched page by page. */
export function fetchMatching(filters: ListAccountsParams): Promise<AccountListItem[]> {
  return fetchAllPages((limit, offset) => listAccounts({ ...filters, limit, offset }));
}

export function useAccountSelection(pageRows: AccountListItem[] | undefined, total: number, filters: ListAccountsParams) {
  return useRowSelection(pageRows, total, filters, fetchMatching);
}

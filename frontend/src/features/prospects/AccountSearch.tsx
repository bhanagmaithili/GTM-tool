import { keepPreviousData } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import { useState } from "react";

import { useListAccounts } from "@/shared/api/generated/accounts/accounts";
import type { AccountListItem } from "@/shared/api/generated/model";
import { useDebounced } from "@/shared/lib/useDebounced";
import { useMe } from "@/shared/session/me";
import { Avatar, SearchInput, Skeleton } from "@/shared/ui";
import { isRep } from "./access";

/** Pick the account to find people at. Reps see their own accounts first. */
export function AccountSearch({ onPick }: { onPick: (account: AccountListItem) => void }) {
  const { data: me } = useMe();
  const [query, setQuery] = useState("");
  const term = useDebounced(query.trim(), 200);
  const mine = !term && isRep(me);
  const accounts = useListAccounts(
    { ...(term ? { q: term } : {}), ...(mine ? { mine: true } : {}), sort: "recent", limit: 12 },
    { query: { enabled: Boolean(me), placeholderData: keepPreviousData } },
  );
  const rows = accounts.data?.items ?? [];

  return (
    <div className="flex flex-col gap-3">
      <SearchInput autoFocus value={query} onChange={setQuery} placeholder="Search accounts by name or domain…" aria-label="Search accounts" />
      <p className="text-xs text-fg-muted">{term ? "Matching accounts" : mine ? "Your accounts, newest first" : "Newest accounts"}</p>
      {accounts.isLoading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 5 }, (_, index) => (
            <Skeleton key={index} className="h-11" />
          ))}
        </div>
      ) : rows.length === 0 ? (
        <p className="py-6 text-center text-sm text-fg-muted">No accounts match. Add the company in Accounts first.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line">
          {rows.map((account) => (
            <li key={account.id}>
              <button
                type="button"
                disabled={account.domain_unresolved}
                onClick={() => onPick(account)}
                className="flex w-full items-center gap-3 px-3 py-2 text-left hover:bg-surface-overlay disabled:cursor-not-allowed disabled:opacity-60"
              >
                <Avatar name={account.name} shape="square" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-fg">{account.name}</span>
                  <span className="block truncate text-xs text-fg-muted">
                    {account.domain_unresolved ? "No real domain yet: enrich the account first" : `${account.domain} · ${account.prospect_count} prospects`}
                  </span>
                </span>
                <ChevronRight aria-hidden className="size-4 text-fg-subtle" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

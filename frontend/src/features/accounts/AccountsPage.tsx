import type { SortingState } from "@tanstack/react-table";
import { ExternalLink, Sparkles } from "lucide-react";
import { useMemo } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import {
  useGetAccountOptions,
  useGetAccountSummary,
  useListAccounts,
} from "@/shared/api/generated/accounts/accounts";
import type { AccountSummary, ListAccountsSort } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, Card, DataTable, EmptyState, Page, PageHeader, Pagination, Skeleton } from "@/shared/ui";
import { accountColumns } from "./accountColumns";
import { AccountFilters } from "./AccountFilters";
import { PAGE_SIZE, useAccountListState, type AccountListState } from "./useAccountListState";

interface Tile {
  key: keyof AccountSummary;
  label: string;
  hint: string;
  apply?: Partial<AccountListState>;
  clear?: Partial<AccountListState>;
  isActive?: (state: AccountListState) => boolean;
}

const TILES: Tile[] = [
  { key: "total", label: "Accounts", hint: "Accounts matching the filters" },
  {
    key: "hot",
    label: "Hot",
    hint: "ICP score 75+",
    apply: { tier: ["hot"] },
    clear: { tier: [] },
    isActive: (s) => s.tier.length === 1 && s.tier[0] === "hot",
  },
  {
    key: "warm",
    label: "Warm",
    hint: "ICP score 50–74",
    apply: { tier: ["warm"] },
    clear: { tier: [] },
    isActive: (s) => s.tier.length === 1 && s.tier[0] === "warm",
  },
  {
    key: "engaged",
    label: "Engaged",
    hint: "Disposition Working or Interested",
    apply: { disposition: ["working", "interested"] },
    clear: { disposition: [] },
    isActive: (s) => s.disposition.join() === "working,interested",
  },
  {
    key: "unenriched",
    label: "Needs enrichment",
    hint: "Never enriched; sorts them first",
    apply: { sort: "unenriched_first" },
    clear: { sort: "recent" },
    isActive: (s) => s.sort === "unenriched_first",
  },
  { key: "prospects", label: "Prospects", hint: "People at these accounts" },
];

const SORT_FOR_COLUMN: Record<string, (desc: boolean) => ListAccountsSort> = {
  name_asc: (desc) => (desc ? "name_desc" : "name_asc"),
  icp_desc: () => "icp_desc",
  recent: () => "recent",
};

export function AccountsPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { state, update, reset, query, hasFilters } = useAccountListState();
  const { data: me } = useMe();
  const { data: options } = useGetAccountOptions({ query: { staleTime: 5 * 60_000 } });
  const { data: team } = useListTeamMembers({ query: { staleTime: 5 * 60_000 } });
  const accounts = useListAccounts(query, { query: { placeholderData: (previous) => previous } });
  const { limit: _limit, offset: _offset, sort: _sort, ...filters } = query;
  const summary = useGetAccountSummary(filters, { query: { placeholderData: (previous) => previous } });

  const columns = useMemo(() => accountColumns(options), [options]);
  const sorting: SortingState =
    state.sort === "name_desc"
      ? [{ id: "name_asc", desc: true }]
      : [{ id: state.sort === "name_asc" ? "name_asc" : state.sort, desc: state.sort !== "name_asc" }];

  return (
    <Page className="p-4 md:p-6">
      <PageHeader
        eyebrow="New Accounts view · pilot"
        title="Accounts"
        description="Every target account, its owners and its signals. Open one for the full record."
        actions={
          <>
            <Button asChild variant="ghost" size="sm">
              <Link to="/account-sourcing">
                <ExternalLink className="h-3.5 w-3.5" /> Classic view
              </Link>
            </Button>
            {me?.is_admin ? (
              <Button asChild variant="primary" size="sm">
                <Link to="/accounts/find">
                  <Sparkles className="h-3.5 w-3.5" /> Find companies
                </Link>
              </Button>
            ) : null}
          </>
        }
      />

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        {TILES.map((tile) => {
          const active = tile.isActive?.(state) ?? false;
          const value = summary.data?.[tile.key];
          const body = (
            <>
              <div className="text-xs text-fg-muted">{tile.label}</div>
              <div className="mt-1 text-xl font-semibold text-fg tabular-nums">
                {value === undefined ? <Skeleton className="h-6 w-12" /> : formatNumber(value)}
              </div>
            </>
          );
          return tile.apply ? (
            <button
              key={tile.key}
              type="button"
              title={tile.hint}
              aria-pressed={active}
              onClick={() => update((active ? tile.clear : tile.apply) ?? {})}
              className={cn(
                "rounded-xl border px-3 py-2.5 text-left transition-colors",
                active ? "border-accent bg-accent-soft" : "border-line bg-surface hover:bg-surface-raised",
              )}
            >
              {body}
            </button>
          ) : (
            <div key={tile.key} title={tile.hint} className="rounded-xl border border-line bg-surface px-3 py-2.5">
              {body}
            </div>
          );
        })}
      </div>

      <Card className="flex min-h-0 flex-col">
        <div className="border-b border-line-subtle p-3">
          <AccountFilters
            state={state}
            update={update}
            reset={reset}
            hasFilters={hasFilters}
            options={options}
            team={team}
          />
        </div>
        <DataTable
          columns={columns}
          rows={accounts.data?.items}
          getRowId={(account) => account.id}
          isLoading={accounts.isLoading}
          error={accounts.error}
          onRetry={() => void accounts.refetch()}
          sorting={sorting}
          onSortingChange={(next) => {
            const [first] = next;
            if (first && SORT_FOR_COLUMN[first.id]) update({ sort: SORT_FOR_COLUMN[first.id](first.desc) });
          }}
          // The record page's back link returns to this list with its filters.
          onRowClick={(account) => navigate(`/accounts/${account.id}`, { state: { from: location.search } })}
          empty={
            <EmptyState
              title={hasFilters ? "No accounts match these filters" : "No accounts yet"}
              description={hasFilters ? "Try removing a filter." : "Find companies to start building your list."}
              action={hasFilters ? <Button onClick={reset}>Reset filters</Button> : undefined}
            />
          }
        />
        <Pagination
          total={accounts.data?.total ?? 0}
          limit={PAGE_SIZE}
          offset={state.page * PAGE_SIZE}
          onOffsetChange={(offset) => update({ page: Math.floor(offset / PAGE_SIZE) })}
        />
      </Card>
    </Page>
  );
}

export default AccountsPage;

import { keepPreviousData } from "@tanstack/react-query";
import type { SortingState } from "@tanstack/react-table";
import { BarChart3, Building2, Download } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { useChannelLabel } from "@/features/marketing/useChannels";
import { useGetAccountOptions, useGetAccountSummary, useListAccounts } from "@/shared/api/generated/accounts/accounts";
import type { AccountListItem, ListAccountsSort } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { columnsFor, pickColumns, resolveColumns, type ColumnLayout } from "@/shared/lib/columns";
import { formatNumber } from "@/shared/lib/format";
import { usePageInRange } from "@/shared/lib/usePageInRange";
import { adminHere } from "@/shared/session/marketing";
import { useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { Button, ColumnChooser, DataTable, EmptyState, IconMark, Page, PageHeader, Pagination, SortMenu, toast } from "@/shared/ui";
import { canEditAccount } from "./access";
import { AccountBulkBar } from "./AccountBulkBar";
import { AccountsActions } from "./AccountsActions";
import { ACCOUNT_COLUMNS, accountColumns } from "./accountColumns";
import { AccountStats } from "./AccountStats";
import { AccountsToolbar } from "./AccountsToolbar";
import { downloadAccountsCsv } from "./exportAccounts";
import { StatusDialog } from "./StatusDialog";
import { ACCOUNT_SORTS, PAGE_SIZE, useAccountListState } from "./useAccountListState";
import { useAccountSelection } from "./useAccountSelection";

const SORT_FOR_COLUMN: Record<string, (desc: boolean) => ListAccountsSort> = {
  name_asc: (desc) => (desc ? "name_desc" : "name_asc"),
  icp_desc: () => "icp_desc",
  intent: () => "intent_desc",
  touched: (desc) => (desc ? "touched_desc" : "touched_asc"),
  recent: () => "recent",
};
// Which column header shows the arrow for a sort.
const COLUMN_FOR_SORT: Partial<Record<ListAccountsSort, { id: string; desc: boolean }>> = {
  name_asc: { id: "name_asc", desc: false },
  name_desc: { id: "name_asc", desc: true },
  icp_desc: { id: "icp_desc", desc: true },
  intent_desc: { id: "intent", desc: true },
  touched_desc: { id: "touched", desc: true },
  touched_asc: { id: "touched", desc: false },
  recent: { id: "recent", desc: true },
};

const FIVE_MINUTES = 5 * 60_000;

export function AccountsPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { data: me } = useMe();
  const isRep = me?.role === "ae" || me?.role === "sdr";
  const { state, update, reset, query, filters, hasFilters } = useAccountListState({ defaultMine: isRep });
  const { data: options } = useGetAccountOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  // Wait for /me so reps don't load everyone's accounts before switching to theirs.
  const accounts = useListAccounts(query, { query: { enabled: Boolean(me), placeholderData: keepPreviousData } });
  const summary = useGetAccountSummary(filters, { query: { enabled: Boolean(me), placeholderData: keepPreviousData } });
  const total = accounts.data?.total ?? 0;
  usePageInRange(accounts.isPlaceholderData ? undefined : accounts.data?.total, state.page, PAGE_SIZE, (page) => update({ page }));
  const selection = useAccountSelection(accounts.data?.items, total, filters);
  const [statusFor, setStatusFor] = useState<AccountListItem | null>(null);
  const [exporting, setExporting] = useState(false);
  const isAdmin = Boolean(me?.is_admin && !me.impersonated_by);
  const marketing = state.origin === "marketing";
  // The marketing role works Marketing Inbound's list with an admin's tools, and only there.
  const manages = adminHere(me, marketing);
  // Each person's own columns and order; new columns show up by their default.
  const [layout, setLayout] = usePreference<ColumnLayout | null>("accounts.columns", null);
  const resolved = useMemo(() => resolveColumns(columnsFor(ACCOUNT_COLUMNS, state.origin), layout), [layout, state.origin]);
  const channelLabel = useChannelLabel(Boolean(state.origin));

  const columns = useMemo(
    () =>
      pickColumns(
        accountColumns({
          options,
          team,
          canAssign: manages,
          marketing,
          // Same rule as the server (access.ts); view-as is read-only.
          canEdit: (a) => canEditAccount(me, a),
          onStatus: setStatusFor,
          from: location.search,
          channelLabel,
        }),
        resolved,
      ),
    [channelLabel, location.search, manages, marketing, me, options, resolved, team],
  );
  const sortedBy = COLUMN_FOR_SORT[state.sort];
  const sorting: SortingState = sortedBy ? [sortedBy] : [];

  const exportAll = async () => {
    setExporting(true);
    try {
      await downloadAccountsCsv({ ...filters, sort: state.sort });
    } catch {
      toast.error("Couldn't export the list. Try again in a moment.");
    } finally {
      setExporting(false);
    }
  };

  const empty = hasFilters ? (
    <EmptyState title="No accounts match these filters" description="Try removing a filter." action={<Button onClick={reset}>Clear filters</Button>} />
  ) : state.mine ? (
    <EmptyState
      title="No accounts are assigned to you yet"
      description="When you're an account's AE or SDR, it shows up here."
      action={<Button onClick={() => update({ mine: false })}>Show all accounts</Button>}
    />
  ) : (
    <EmptyState title="No accounts yet" description="Add one by hand or import a file. Accounts Annie approves in Sales Sourcing land here once assigned." />
  );

  return (
    <Page className="h-full">
      <PageHeader
        icon={
          <IconMark>
            <Building2 />
          </IconMark>
        }
        title="Accounts"
        meta={accounts.data ? formatNumber(total) : undefined}
        actions={
          <>
            {marketing ? (
              <Button asChild size="sm" variant="ghost">
                <Link to="/marketing-inbound">
                  <BarChart3 /> Marketing performance
                </Link>
              </Button>
            ) : null}
            <Button size="sm" loading={exporting} disabled={!total} onClick={() => void exportAll()}>
              <Download /> Export
            </Button>
            {manages ? (
              <AccountsActions
                team={team}
                origin={marketing ? "marketing" : undefined}
                adminTools={isAdmin}
                onViewImport={(batch) => update({ batch, mine: false, origin: "all" })}
              />
            ) : null}
          </>
        }
      />
      <AccountsToolbar state={state} update={update} reset={reset} hasFilters={hasFilters} options={options} team={team} />
      <AccountStats
        summary={summary.data}
        state={state}
        update={update}
        actions={
          <div className="flex items-center gap-1">
            <ColumnChooser columns={resolved} onChange={setLayout} />
            <SortMenu options={ACCOUNT_SORTS} value={state.sort} onChange={(sort) => update({ sort })} />
          </div>
        }
      />
      {selection.canSelectAll || selection.isAll ? (
        <div className="border-b border-line bg-selected px-4 py-1.5 text-center text-sm text-fg md:px-6">
          {selection.isAll ? `All ${formatNumber(total)} matching accounts are selected. ` : `All ${accounts.data?.items.length} on this page are selected. `}
          <button type="button" className="font-medium text-accent hover:underline" onClick={selection.isAll ? selection.clear : selection.selectAll}>
            {selection.isAll ? "Clear selection" : `Select all ${formatNumber(total)} matching accounts`}
          </button>
        </div>
      ) : null}
      <DataTable
        className="flex-1"
        columns={columns}
        rows={accounts.data?.items}
        getRowId={(account) => account.id}
        isLoading={accounts.isLoading || !me}
        error={accounts.error}
        onRetry={() => void accounts.refetch()}
        sorting={sorting}
        onSortingChange={([first]) => {
          if (first && SORT_FOR_COLUMN[first.id]) update({ sort: SORT_FOR_COLUMN[first.id](first.desc) });
        }}
        onRowClick={(account) => navigate(`/accounts/${account.id}`, { state: { from: location.search } })}
        selection={selection.tableSelection}
        empty={empty}
      />
      <Pagination total={total} limit={PAGE_SIZE} offset={state.page * PAGE_SIZE} onOffsetChange={(offset) => update({ page: Math.floor(offset / PAGE_SIZE) })} />
      <AccountBulkBar
        selection={selection}
        options={options}
        team={team}
        canAssign={manages}
        origin={marketing ? "marketing" : undefined}
        exportParams={{ ...filters, sort: state.sort }}
      />
      {statusFor ? <StatusDialog account={statusFor} options={options} open onOpenChange={(open) => !open && setStatusFor(null)} /> : null}
    </Page>
  );
}

export default AccountsPage;

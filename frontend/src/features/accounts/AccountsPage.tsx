import { keepPreviousData } from "@tanstack/react-query";
import type { SortingState } from "@tanstack/react-table";
import { BarChart3, Building2, Download } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { useChannelLabel } from "@/features/marketing/useChannels";
import { useGetAccountOptions, useGetAccountSummary, useListAccounts } from "@/shared/api/generated/accounts/accounts";
import type { AccountListItem, ListAccountsSort } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { columnsFor, pickColumns, resolveColumns, type ColumnLayout } from "@/shared/lib/columns";
import { formatNumber } from "@/shared/lib/format";
import { usePageInRange } from "@/shared/lib/usePageInRange";
import { adminHere } from "@/shared/session/marketing";
import { useCan, useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { Button, ColumnChooser, DataTable, EmptyState, IconMark, Page, PageHeader, Pagination, SortMenu, toast } from "@/shared/ui";
import { canEditAccount } from "./access";
import { AccountBulkBar } from "./AccountBulkBar";
import { AccountsActions } from "./AccountsActions";
import { accountColumns, columnsForPersona } from "./accountColumns";
import { AccountStats } from "./AccountStats";
import { AccountsToolbar } from "./AccountsToolbar";
import { downloadAccountsCsv } from "./exportAccounts";
import { StatusDialog } from "./StatusDialog";
import { accountsPersona, usesReviewerViews } from "./persona";
import { ACCOUNT_SORTS, PAGE_SIZE, useAccountListState } from "./useAccountListState";
import { useAccountSelection } from "./useAccountSelection";
import { ListKeysHelp } from "./ListKeysHelp";
import { useListKeys } from "./useListKeys";
import { useViewCounts } from "./useViewCounts";
import { ViewTabs } from "./ViewTabs";
import { applyView, isEdited, viewsFor, type View } from "./views";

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
  const { state, update, query, filters, hasFilters } = useAccountListState({ defaultMine: isRep });
  const persona = accountsPersona(me?.role);
  const canSales = useCan("review_sales_sourcing");
  const canPartner = useCan("review_partner_sourcing");
  const views = useMemo(() => viewsFor(persona, usesReviewerViews(persona, canSales, canPartner)), [canPartner, canSales, persona]);
  const [savedView, saveView] = usePreference<string | null>("accounts.view", null);
  const counts = useViewCounts(views, Boolean(me));
  const currentView = views.find((view) => view.id === state.view);
  const pickView = useCallback(
    (view: View) => {
      saveView(view.id);
      update(applyView(state, view));
    },
    [saveView, state, update],
  );
  // Opening /accounts with nothing in the URL starts on the person's view. A link with filters keeps exactly those.
  useEffect(() => {
    if (!me || state.view || location.search) return;
    const start = views.find((view) => view.id === savedView) ?? views[0];
    if (start) update(applyView(state, start));
  }, [location.search, me, savedView, state, update, views]);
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
  const [showKeys, setShowKeys] = useState(false);
  const isAdmin = Boolean(me?.is_admin && !me.impersonated_by);
  const marketing = state.origin === "marketing";
  // The marketing role works Marketing Inbound's list with an admin's tools, and only there.
  const manages = adminHere(me, marketing);
  // Each person's own columns and order; new columns show up by their default.
  const [layout, setLayout] = usePreference<ColumnLayout | null>("accounts.columns", null);
  const offered = useMemo(() => columnsFor(columnsForPersona(persona), state.origin), [persona, state.origin]);
  const resolved = useMemo(() => resolveColumns(offered, layout), [layout, offered]);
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
  const openRow = useCallback((account: AccountListItem) => navigate(`/accounts/${account.id}`, { state: { from: location.search } }), [location.search, navigate]);
  const focused = useListKeys({
    rows: accounts.data?.items,
    onOpen: openRow,
    onToggle: (account) => {
      const next = new Set(selection.tableSelection.selected);
      if (next.has(account.id)) next.delete(account.id);
      else next.add(account.id);
      selection.tableSelection.onChange(next);
    },
    onView: (index) => {
      const view = views[index];
      if (view) pickView(view);
    },
    onHelp: () => setShowKeys(true),
  });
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

  const everyone = views.find((view) => view.id === "everyone" || view.id === "all");
  const resetView = () => {
    if (currentView) update(applyView({ ...state, status: [], tier: [], fit: [], disposition: [], event: [], intent: [], journey: [], hq: [], channel: [], q: "", batch: "" }, currentView));
  };
  const empty = state.view === "no_owner" ? (
    <EmptyState title="Every account has an AE." />
  ) : state.mine && state.view === "mine" ? (
    <EmptyState
      title="No accounts are assigned to you yet"
      description="When you're an account's AE or SDR, it shows up here."
      action={everyone ? <Button onClick={() => pickView(everyone)}>See everyone's</Button> : undefined}
    />
  ) : hasFilters ? (
    <EmptyState title="No accounts match." action={<Button onClick={resetView}>Clear filters</Button>} />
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
            <Button size="sm" variant="secondary" loading={exporting} disabled={!total} onClick={() => void exportAll()}>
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
      <ViewTabs views={views} counts={counts} active={state.view} edited={isEdited(state, currentView)} onPick={pickView} onReset={resetView} dataIssues={isAdmin && usesReviewerViews(persona, canSales, canPartner)} />
      <AccountsToolbar state={state} update={update} reset={resetView} hasFilters={isEdited(state, currentView)} options={options} summary={summary.data} team={team} marketing={persona === "marketing"} />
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
        onRowClick={openRow}
        rowClassName={(account) => (accounts.data?.items[focused]?.id === account.id ? "bg-selected" : undefined)}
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
      {showKeys ? <ListKeysHelp onClose={() => setShowKeys(false)} /> : null}
    </Page>
  );
}

export default AccountsPage;

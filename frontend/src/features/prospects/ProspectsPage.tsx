import { keepPreviousData } from "@tanstack/react-query";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { UsersRound } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import type { ColumnLayout } from "@/shared/lib/columns";
import type { ProspectListItem } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { useGetProspectOptions, useGetProspectSummary, useGetProspectZoneCounts, useListProspects } from "@/shared/api/generated/prospects/prospects";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { columnsFor, pickColumns, resolveColumns } from "@/shared/lib/columns";
import { datedFilename, downloadCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import { hasFlag } from "@/shared/lib/picklists";
import { useNow } from "@/shared/lib/useNow";
import { usePageInRange } from "@/shared/lib/usePageInRange";
import { adminHere } from "@/shared/session/marketing";
import { useCan, useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { Button, ColumnChooser, DataTable, EmptyState, IconMark, Page, PageHeader, Pagination, Segmented, SortMenu, toast } from "@/shared/ui";
import { ListKeysHelp } from "@/features/accounts/ListKeysHelp";
import { accountsPersona, usesReviewerViews } from "@/features/accounts/persona";
import { useListKeys } from "@/features/accounts/useListKeys";
import { CallScreen } from "@/features/calls/CallScreen";
import { NoNumber } from "@/features/calls/NoNumber";
import { useChannelLabel } from "@/features/marketing/useChannels";
import { useCallBlock } from "@/features/calls/useCallBlock";
import { canAssignProspect, canEditProspect, canLogCall } from "./access";
import { AccountGroups } from "./AccountGroups";
import { AddProspectDialog } from "./AddProspectDialog";
import { prospectsCsv } from "./exportCsv";
import { UploadProspectsDialog } from "./UploadProspectsDialog";
import { columnsForPersona, prospectColumns } from "./prospectColumns";
import { ProspectBulkBar } from "./ProspectBulkBar";
import { ProspectSavedViews } from "./ProspectSavedViews";
import { ProspectStats } from "./ProspectStats";
import { ProspectStatusDialog } from "./ProspectStatusDialog";
import { ProspectsToolbar } from "./ProspectsToolbar";
import { ProspectReviewActions } from "./ProspectReviewActions";
import { RestoreProspect } from "./RestoreProspect";
import { ProspectsActions } from "./ProspectsActions";
import { fetchMatching, useProspectSelection } from "./useProspectSelection";
import { PAGE_SIZE, PROSPECT_SORTS, useProspectListState, type ProspectSort } from "./useProspectListState";
import { useProspectViews } from "./useProspectViews";
import { ViewTabs } from "./ViewTabs";

const SORT_FOR_COLUMN: Record<string, (desc: boolean) => ProspectSort> = {
  name_asc: (desc) => (desc ? "name_desc" : "name_asc"),
  company_asc: (desc) => (desc ? "company_desc" : "company_asc"),
  followup: () => "followup",
  touched: (desc) => (desc ? "touched" : "touched_asc"),
  recent: () => "recent",
};

function sortingFor(sort: ProspectSort): SortingState {
  if (sort === "name_desc") return [{ id: "name_asc", desc: true }];
  if (sort === "company_desc") return [{ id: "company_asc", desc: true }];
  if (sort === "touched_asc") return [{ id: "touched", desc: false }];
  return [{ id: sort, desc: sort === "touched" || sort === "recent" }];
}

const FIVE_MINUTES = 5 * 60_000;

export function ProspectsPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const now = useNow();
  const { data: me } = useMe();
  const rep = me?.role === "ae" || me?.role === "sdr";
  const { state, update, query, filters } = useProspectListState({ defaultMine: rep });
  const persona = accountsPersona(me?.role);
  const canSales = useCan("review_sales_sourcing");
  const canPartner = useCan("review_partner_sourcing");
  const reviewer = usesReviewerViews(persona, canSales, canPartner);
  const { views, counts, currentView, pickView, edited, offerSave, resetView, saved, openSaved, saveCurrent, savedActiveId } = useProspectViews({ me, persona, reviewer, state, update });
  const { data: options } = useGetProspectOptions({ query: { staleTime: FIVE_MINUTES } });
  const zoneCounts = useGetProspectZoneCounts(filters, { query: { staleTime: 60_000 } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const [grouped, setGrouped] = usePreference<boolean>("prospects.group_by_account", false);
  // Whichever way someone got to the list of who's waiting, the buttons are there.
  const waitingView = state.view === "waiting_review" || state.prospect_status.join() === "pending_review";
  // Read in account order, whatever sort the view has, so a page break doesn't split an account or scatter its people.
  const listQuery = grouped ? { ...query, sort: state.sort === "company_desc" ? ("company_desc" as const) : ("company_asc" as const) } : query;
  // Wait for /me so reps don't load everyone's prospects before switching to theirs.
  const prospects = useListProspects(listQuery, { query: { enabled: Boolean(me), placeholderData: keepPreviousData } });
  const summary = useGetProspectSummary(filters, { query: { enabled: Boolean(me), placeholderData: keepPreviousData } });
  const total = prospects.data?.total ?? 0;
  usePageInRange(prospects.isPlaceholderData ? undefined : prospects.data?.total, state.page, PAGE_SIZE, (page) => update({ page }));
  const selection = useProspectSelection(prospects.data?.items, total, filters);
  const [layout, setLayout] = usePreference<ColumnLayout | null>("prospects.columns", null);
  const [statusFor, setStatusFor] = useState<ProspectListItem | null>(null);
  const [exporting, setExporting] = useState(false);
  const [showKeys, setShowKeys] = useState(false);
  const [params, setParams] = useSearchParams();
  const [uploading, setUploading] = useState(false);
  const adding = params.get("new") === "prospect";
  const setAdding = (open: boolean) =>
    setParams((current) => {
      const copy = new URLSearchParams(current);
      if (open) copy.set("new", "prospect");
      else copy.delete("new");
      return copy;
    });
  // Marketing Inbound leads are added and uploaded by admins and the marketing role, whose admin-level rights stay in Marketing Inbound.
  const marketing = state.origin === "marketing" ? ("marketing" as const) : undefined;
  const isAdmin = Boolean(me?.is_admin && !me.view_only);
  const manages = adminHere(me, Boolean(marketing));
  const canAdd = Boolean(me && !me.view_only) && (!marketing || manages);
  const canUpload = canAdd && Boolean(me && (marketing ? manages : me.capabilities.includes("prospect_migration")));
  // A run of calls leaves out anyone marked do not contact, a number we know is wrong, and people nobody has given a title yet.
  const isCallable = (p: ProspectListItem) => !p.do_not_contact && p.phone_status !== "invalid" && Boolean(p.phone) && Boolean(p.title);
  const callable = useMemo(() => prospects.data?.items.filter(isCallable), [prospects.data?.items]);
  const block = useCallBlock(callable, options?.statuses);
  // Calling runs down everything the search and view found, not only the page on screen (Rakesh, 5 Nov: many accounts at once).
  const startCalling = async () => {
    try {
      const everyone = prospects.data && prospects.data.total > (prospects.data.items.length ?? 0) ? (await fetchMatching({ ...filters, sort: state.sort })).filter(isCallable) : (callable ?? []);
      if (!block.startWith(everyone)) toast.info("Nobody in this list can be called.");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't load the list to call");
    }
  };
  // Skipped for having no number to dial: Re-enrich is offered for them (4 Nov 2026).
  const noNumber = useMemo(() => (prospects.data?.items ?? []).filter((p) => !p.do_not_contact && p.title && (!p.phone || p.phone_status === "invalid") && !hasFlag(options?.statuses, p.status, "no_calls")).map((p) => ({ id: p.id, name: p.name })), [prospects.data?.items, options?.statuses]);
  const openCall = block.open;
  const calls = Boolean(me && canLogCall(me, { owner: null, sdr: null }));

  const offered = useMemo(() => columnsFor(columnsForPersona(persona), state.origin || "sales"), [persona, state.origin]);
  const resolved = useMemo(() => resolveColumns(offered, layout), [layout, offered]);
  const channelLabel = useChannelLabel();
  const columns = useMemo(() => {
    const picked = pickColumns(
      prospectColumns({
        options,
        team,
        canEdit: (p) => canEditProspect(me, p),
        canAssign: (p) => canAssignProspect(me, p),
        onStatus: setStatusFor,
        accountHref: (id) => `/accounts/${id}`,
        linkState: { from: location.search },
        now,
        onCall: calls ? (p) => openCall(p.id, p.phone) : undefined,
        channelLabel,
        reviewer,
      }),
      resolved,
    );
    if (!waitingView) return picked;
    // Deciding needs the person, their reach and their team, and room for the buttons.
    const review: ColumnDef<ProspectListItem, unknown> = { id: "review", header: "Review", meta: { className: "max-md:hidden" }, cell: ({ row: { original: p } }) => (p.prospect_status === "pending_review" ? <ProspectReviewActions prospectId={p.id} sdrId={p.sdr?.id} ownerId={p.owner?.id} name={p.name} account={p.account ? { id: p.account.id, name: p.account.name } : null} /> : p.prospect_status === "rejected" ? <RestoreProspect prospectId={p.id} name={p.name} /> : null) };
    return [...picked.filter((column) => column.id !== "recent" && column.id !== "touched" && column.id !== "campaign"), review];
  }, [calls, channelLabel, location.search, me, now, openCall, options, resolved, reviewer, team, waitingView]);
  const openRow = useCallback((prospect: ProspectListItem) => navigate(`/prospects/${prospect.id}`, { state: { from: location.search } }), [location.search, navigate]);
  const focused = useListKeys({
    rows: prospects.data?.items,
    onOpen: openRow,
    onToggle: (prospect) => {
      const next = new Set(selection.tableSelection.selected);
      if (next.has(prospect.id)) next.delete(prospect.id);
      else next.add(prospect.id);
      selection.tableSelection.onChange(next);
    },
    onView: (index) => {
      const view = views[index];
      if (view) pickView(view);
    },
    onHelp: () => setShowKeys(true),
    searchLabel: "Search prospects",
  });

  const exportAll = async () => {
    setExporting(true);
    try {
      const rows = await fetchMatching(filters);
      if (await downloadCsv(datedFilename("prospects"), prospectsCsv(rows, options))) toast.success(`Exported ${formatNumber(rows.length)} prospects`);
    } catch {
      toast.error("Couldn't export the list. Try again in a moment.");
    } finally {
      setExporting(false);
    }
  };

  const everyone = views.find((view) => view.id === "everyone" || view.id === "all");
  const empty =
    state.view === "waiting_review" ? (
      <EmptyState title="Nobody is waiting for review." />
    ) : state.view === "never_called" ? (
      <EmptyState title="You've called everyone with a number." />
    ) : state.view === "mine" ? (
      <EmptyState
        title="Nobody is assigned to you yet"
        description="When you're someone's AE or SDR, they show up here."
        action={everyone ? <Button onClick={() => pickView(everyone)}>See everyone's</Button> : undefined}
      />
    ) : (
      <EmptyState title="No people match." action={edited ? <Button onClick={resetView}>Clear filters</Button> : undefined} />
    );

  return (
    <Page className="h-full">
      <PageHeader
        icon={
          <IconMark>
            <UsersRound />
          </IconMark>
        }
        title="Prospects"
        meta={prospects.data ? formatNumber(total) : undefined}
        actions={
          <ProspectsActions
            marketing={Boolean(marketing)}
            exporting={exporting}
            canExport={Boolean(total)}
            onExport={() => void exportAll()}
            rep={rep}
            canAdd={canAdd}
            canUpload={canUpload}
            onAdd={() => setAdding(true)}
            onUpload={() => setUploading(true)}
            onStartCalling={rep && calls ? () => void startCalling() : undefined}
            callingDisabled={!block.first}
          />
        }
      />
      <ViewTabs views={views} counts={counts} active={state.view} edited={edited} onPick={pickView} onReset={resetView}>
        <ProspectSavedViews views={saved.views} activeId={savedActiveId} onOpen={openSaved} onSave={saveCurrent} onDelete={saved.remove} offerSave={offerSave} readOnly={Boolean(me?.view_only)} />
      </ViewTabs>
      <ProspectsToolbar state={state} update={update} reset={resetView} hasFilters={edited} options={options} team={team} marketing={persona === "marketing"} view={currentView} zones={zoneCounts.data} />
      {rep && calls ? (
        <div className="px-4 pt-3 md:px-6">
          <NoNumber people={noNumber} onFound={() => void prospects.refetch()} />
        </div>
      ) : null}
      {isAdmin ? (
        <div className="px-4 pt-2 text-xs md:px-6">
          <Link to="/prospects/phone-not-found" className="text-accent hover:underline">
            Phone number not found
          </Link>
        </div>
      ) : null}
      <ProspectStats
        summary={summary.data}
        state={state}
        update={update}
        actions={
          <div className="flex items-center gap-1 max-md:hidden">
            <Segmented
              label="Group"
              options={[
                { value: "people", label: "People" },
                { value: "account", label: "By account" },
              ]}
              value={grouped ? "account" : "people"}
              onChange={(value) => {
                setGrouped(value === "account");
                update({ page: 0 });
              }}
            />
            {grouped ? null : (
              <>
                <ColumnChooser columns={resolved} onChange={setLayout} />
                <SortMenu options={PROSPECT_SORTS} value={state.sort} onChange={(sort) => update({ sort })} />
              </>
            )}
          </div>
        }
      />
      {selection.canSelectAll || selection.isAll ? (
        <div className="border-b border-line bg-selected px-4 py-1.5 text-center text-sm text-fg md:px-6">
          {selection.isAll ? `All ${formatNumber(total)} matching prospects are selected. ` : `All ${prospects.data?.items.length} on this page are selected. `}
          <button type="button" className="font-medium text-accent hover:underline" onClick={selection.isAll ? selection.clear : selection.selectAll}>
            {selection.isAll ? "Clear selection" : `Select all ${formatNumber(total)} matching prospects`}
          </button>
        </div>
      ) : null}
      {/* A failed or empty list says so in the table. */}
      {grouped && !prospects.error && prospects.data?.items.length !== 0 ? (
        <AccountGroups rows={prospects.data?.items} options={options} now={now} linkState={{ from: location.search }} onCall={calls ? (p) => openCall(p.id, p.phone) : undefined} review={waitingView} canEnroll={Boolean(me && !me.view_only && (me.is_admin || rep))} />
      ) : (
        <DataTable
          className="flex-1"
          columns={columns}
          rows={prospects.data?.items}
          getRowId={(prospect) => prospect.id}
          isLoading={prospects.isLoading || !me}
          error={prospects.error}
          onRetry={() => void prospects.refetch()}
          sorting={sortingFor(state.sort)}
          onSortingChange={([first]) => {
            if (first && SORT_FOR_COLUMN[first.id]) update({ sort: SORT_FOR_COLUMN[first.id](first.desc) });
          }}
          onRowClick={openRow}
          rowClassName={(prospect) => (prospects.data?.items[focused]?.id === prospect.id ? "bg-selected" : undefined)}
          selection={selection.tableSelection}
          empty={empty}
        />
      )}
      <Pagination total={total} limit={PAGE_SIZE} offset={state.page * PAGE_SIZE} onOffsetChange={(offset) => update({ page: Math.floor(offset / PAGE_SIZE) })} />
      <ProspectBulkBar selection={selection} options={options} team={team} me={me} marketing={Boolean(marketing)} reviewing={waitingView} fixing={state.view === "needs_data"} />
      {statusFor ? <ProspectStatusDialog prospect={statusFor} options={options?.statuses} open onOpenChange={(open) => !open && setStatusFor(null)} /> : null}
      <CallScreen target={block.target} onClose={block.close} next={block.next} onAdvance={block.advance} />
      {adding && canAdd ? <AddProspectDialog origin={marketing} onClose={() => setAdding(false)} /> : null}
      {uploading ? <UploadProspectsDialog origin={marketing} isAdmin={isAdmin} onClose={() => setUploading(false)} /> : null}
      {showKeys ? <ListKeysHelp onClose={() => setShowKeys(false)} /> : null}
    </Page>
  );
}

export default ProspectsPage;

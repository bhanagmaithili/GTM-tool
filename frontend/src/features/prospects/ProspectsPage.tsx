import { keepPreviousData } from "@tanstack/react-query";
import type { SortingState } from "@tanstack/react-table";
import { BarChart3, Download, FileUp, PhoneCall, Plus, UserSearch, UsersRound } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import type { ColumnLayout } from "@/shared/lib/columns";
import type { ListProspectsSort, ProspectListItem } from "@/shared/api/generated/model";
import { useGetProspectOptions, useGetProspectSummary, useListProspects } from "@/shared/api/generated/prospects/prospects";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { columnsFor, pickColumns, resolveColumns } from "@/shared/lib/columns";
import { datedFilename, downloadCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { usePageInRange } from "@/shared/lib/usePageInRange";
import { adminHere } from "@/shared/session/marketing";
import { useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { Button, ColumnChooser, DataTable, EmptyState, IconMark, Page, PageHeader, Pagination, Segmented, SortMenu, toast } from "@/shared/ui";
import { CallScreen } from "@/features/calls/CallScreen";
import { useChannelLabel } from "@/features/marketing/useChannels";
import { useCallBlock } from "@/features/calls/useCallBlock";
import { canAssignProspect, canEditProspect, canFindPeople, canLogCall, isRep } from "./access";
import { AddProspectDialog } from "./AddProspectDialog";
import { prospectsCsv } from "./exportCsv";
import { ProspectBoard } from "./ProspectBoard";
import { UploadProspectsDialog } from "./UploadProspectsDialog";
import { FindPeopleSheet } from "./FindPeopleSheet";
import { PROSPECT_COLUMNS, prospectColumns } from "./prospectColumns";
import { ProspectBulkBar } from "./ProspectBulkBar";
import { ProspectStats } from "./ProspectStats";
import { ProspectStatusDialog } from "./ProspectStatusDialog";
import { ProspectsToolbar } from "./ProspectsToolbar";
import { fetchMatching, useProspectSelection } from "./useProspectSelection";
import { PAGE_SIZE, PROSPECT_SORTS, useProspectListState } from "./useProspectListState";

const SORT_FOR_COLUMN: Record<string, (desc: boolean) => ListProspectsSort> = {
  name_asc: (desc) => (desc ? "name_desc" : "name_asc"),
  company_asc: (desc) => (desc ? "company_desc" : "company_asc"),
  followup: () => "followup",
  touched: () => "touched",
  recent: () => "recent",
};

function sortingFor(sort: ListProspectsSort): SortingState {
  if (sort === "name_desc") return [{ id: "name_asc", desc: true }];
  if (sort === "company_desc") return [{ id: "company_asc", desc: true }];
  return [{ id: sort, desc: sort === "touched" || sort === "recent" }];
}

const FIVE_MINUTES = 5 * 60_000;

export function ProspectsPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const now = useNow();
  const { data: me } = useMe();
  const { state, update, reset, query, filters, hasFilters } = useProspectListState({ defaultMine: isRep(me) });
  const { data: options } = useGetProspectOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  // Wait for /me so reps don't load everyone's prospects before switching to theirs.
  const prospects = useListProspects(query, { query: { enabled: Boolean(me), placeholderData: keepPreviousData } });
  const summary = useGetProspectSummary(filters, { query: { enabled: Boolean(me), placeholderData: keepPreviousData } });
  const total = prospects.data?.total ?? 0;
  usePageInRange(prospects.isPlaceholderData ? undefined : prospects.data?.total, state.page, PAGE_SIZE, (page) => update({ page }));
  const selection = useProspectSelection(prospects.data?.items, total, filters);
  const [layout, setLayout] = usePreference<ColumnLayout | null>("prospects.columns", null);
  const [view, setView] = usePreference<"table" | "board">("prospects.view", "table");
  const [statusFor, setStatusFor] = useState<ProspectListItem | null>(null);
  const [finding, setFinding] = useState(false);
  const [exporting, setExporting] = useState(false);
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
  const isAdmin = Boolean(me?.is_admin && !me.impersonated_by);
  const manages = adminHere(me, Boolean(marketing));
  const canAdd = Boolean(me && !me.impersonated_by) && (!marketing || manages);
  const canUpload = canAdd && Boolean(me && (marketing ? manages : me.capabilities.includes("prospect_migration")));
  const block = useCallBlock(prospects.data?.items, options?.statuses);
  const openCall = block.open;
  const calls = Boolean(me && canLogCall(me, { owner: null, sdr: null }));

  const resolved = useMemo(() => resolveColumns(columnsFor(PROSPECT_COLUMNS, state.origin), layout), [layout, state.origin]);
  const channelLabel = useChannelLabel(Boolean(state.origin));
  const columns = useMemo(
    () =>
      pickColumns(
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
        }),
        resolved,
      ),
    [calls, channelLabel, location.search, me, now, openCall, options, resolved, team],
  );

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

  const empty = hasFilters ? (
    <EmptyState title="No prospects match these filters" description="Try removing a filter." action={<Button onClick={reset}>Clear filters</Button>} />
  ) : state.mine ? (
    <EmptyState
      title="No prospects are assigned to you yet"
      description="When you're a prospect's AE or SDR, they show up here. Claim prospects from the full list."
      action={<Button onClick={() => update({ mine: false })}>Show all prospects</Button>}
    />
  ) : (
    <EmptyState title="No prospects yet" description="Find people at your accounts and add them as prospects." />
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
          <>
            <Segmented
              label="View"
              options={[
                { value: "table", label: "Table" },
                { value: "board", label: "Board" },
              ]}
              value={view}
              onChange={setView}
            />
            {calls ? (
              <Button size="sm" disabled={!block.first} onClick={() => block.first && block.open(block.first.id, block.first.phone)} title="Call down this page, one prospect after another">
                <PhoneCall /> <span className="max-sm:hidden">Start calling</span>
              </Button>
            ) : null}
            {marketing ? (
              <Button asChild size="sm" variant="ghost">
                <Link to="/marketing-inbound">
                  <BarChart3 /> <span className="max-sm:hidden">Marketing performance</span>
                </Link>
              </Button>
            ) : null}
            <Button size="sm" loading={exporting} disabled={!total} onClick={() => void exportAll()}>
              <Download /> <span className="max-sm:hidden">Export</span>
            </Button>
            {canUpload ? (
              <Button size="sm" onClick={() => setUploading(true)}>
                <FileUp /> <span className="max-sm:hidden">Upload</span>
              </Button>
            ) : null}
            {canAdd ? (
              <Button size="sm" onClick={() => setAdding(true)}>
                <Plus /> <span className="max-sm:hidden">Add</span>
              </Button>
            ) : null}
            {canFindPeople(me) ? (
              <Button variant="primary" size="sm" onClick={() => setFinding(true)}>
                <UserSearch /> Find people
              </Button>
            ) : null}
          </>
        }
      />
      <ProspectsToolbar state={state} update={update} reset={reset} hasFilters={hasFilters} options={options} team={team} />
      <ProspectStats
        summary={summary.data}
        state={state}
        update={update}
        actions={
          <>
            <ColumnChooser columns={resolved} onChange={setLayout} />
            <SortMenu options={PROSPECT_SORTS} value={state.sort} onChange={(sort) => update({ sort })} />
          </>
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
      {view === "board" ? (
        <ProspectBoard rows={prospects.data?.items} options={options} now={now} linkState={{ from: location.search }} onCall={calls ? (p) => openCall(p.id, p.phone) : undefined} />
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
          onRowClick={(prospect) => navigate(`/prospects/${prospect.id}`, { state: { from: location.search } })}
          selection={selection.tableSelection}
          empty={empty}
        />
      )}
      <Pagination total={total} limit={PAGE_SIZE} offset={state.page * PAGE_SIZE} onOffsetChange={(offset) => update({ page: Math.floor(offset / PAGE_SIZE) })} />
      <ProspectBulkBar selection={selection} options={options} team={team} me={me} marketing={Boolean(marketing)} />
      {statusFor ? (
        <ProspectStatusDialog prospect={statusFor} options={options?.statuses} open onOpenChange={(open) => !open && setStatusFor(null)} />
      ) : null}
      {finding ? <FindPeopleSheet open onOpenChange={setFinding} /> : null}
      <CallScreen target={block.target} onClose={block.close} next={block.next} onAdvance={block.advance} />
      {adding && canAdd ? <AddProspectDialog origin={marketing} onClose={() => setAdding(false)} /> : null}
      {uploading ? <UploadProspectsDialog origin={marketing} isAdmin={isAdmin} onClose={() => setUploading(false)} /> : null}
    </Page>
  );
}

export default ProspectsPage;

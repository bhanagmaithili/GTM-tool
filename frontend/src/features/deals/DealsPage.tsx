import { DrillFilterChip } from "@/features/analytics/journey/DrillFilterChip";
import { keepPreviousData } from "@tanstack/react-query";
import { Download, KanbanSquare, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { useBoardStream } from "./useBoardStream";
import type { DealCard } from "@/shared/api/generated/model";
import { useGetDealOptions, useListDeals } from "@/shared/api/generated/deals/deals";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { datedFilename, downloadCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Pagination, Segmented, SortMenu } from "@/shared/ui";
import { DealBulkBar } from "./DealBulkBar";
import { DealPeek } from "./DealPeek";
import { DealsTable } from "./DealsTable";
import { PlanFilterChip } from "@/features/plan/PlanFilterChip";
import { DEAL_LISTS } from "@/features/plan/planFilter";
import { DealsToolbar } from "./DealsToolbar";
import { dealsCsv } from "./exportCsv";
import { NewDealDialog } from "./NewDealDialog";
import { PipelineBoard } from "./PipelineBoard";
import { PipelineSummary } from "./PipelineSummary";
import { StageMoveDialog, type PendingMove } from "./StageMoveDialog";
import { DEAL_SORTS, noFilters, useDealListState } from "./useDealListState";
import { useDealPeek } from "./useDealPeek";
import { useRefreshDeals } from "./useRefreshDeals";
import { useSearchOpen } from "./useSearchOpen";
import { usePageWorkspace } from "@/shared/session/workspace";

const FIVE_MINUTES = 5 * 60_000;
const TABLE_PAGE = 50;

export function DealsPage() {
  const now = useNow();
  const { data: me } = useMe();
  const workspace = usePageWorkspace();
  const { state, update, reset, query, hasFilters } = useDealListState({ defaultMine: me?.role === "ae" || me?.role === "sdr" });
  const { data: options } = useGetDealOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  // Wait for /me so reps don't load the whole pipeline before switching to theirs.
  const deals = useListDeals(query, { query: { enabled: Boolean(me), placeholderData: keepPreviousData } });
  const items = deals.data?.items;
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [move, setMove] = useState<PendingMove | null>(null);
  const [creating, setCreating] = useState<{ stage?: string } | null>(null);
  // Quick create (and old /pipeline?new=deal links) open the form through the URL.
  const [params, setParams] = useSearchParams();
  const fromLink = params.get("new") === "deal";
  const closeCreate = () => {
    setCreating(null);
    if (fromLink)
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          next.delete("new");
          return next;
        },
        { replace: true },
      );
  };
  const [page, setPage] = useState(0);

  const queryKey = JSON.stringify(query);
  useEffect(() => {
    setSelected(new Set());
    setPage(0);
  }, [queryKey]);

  // Anyone's change, here or on the classic board, refreshes this one (bursts coalesce).
  const refresh = useRefreshDeals();
  const timer = useRef<number | undefined>(undefined);
  useBoardStream(() => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => refresh(), 500);
  }, Boolean(me));
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const chosen = useMemo(() => (items ?? []).filter((deal) => selected.has(deal.id)), [items, selected]);
  const toggle = (id: string, on: boolean) =>
    setSelected((current) => {
      const next = new Set(current);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  const total = items?.length ?? 0;
  const pageRows = state.view === "table" ? items?.slice(page * TABLE_PAGE, (page + 1) * TABLE_PAGE) : items;
  // A deal opens in the side panel, so reps can click through deals without leaving the board.
  const peek = useDealPeek({ deals: pageRows, view: state.view, options, onlyStages: state.stage, sort: state.sort });
  const open = (deal: DealCard) => peek.open(deal.id);
  const openSearch = useSearchOpen({ q: state.q, deals: items, settled: !deals.isFetching && !deals.isPlaceholderData, open: peek.open, search: (q) => update({ q }) });

  // A search that finds nothing here may be someone else's deal: one click searches every deal.
  const narrowed = state.mine || Object.entries(noFilters()).some(([key, value]) => JSON.stringify(state[key as keyof typeof state]) !== JSON.stringify(value));
  const empty = state.q && narrowed ? (
    <EmptyState
      title={`No deal matches "${state.q}" here`}
      description={state.mine ? "It may be a teammate's deal." : "A filter may be hiding it."}
      action={<Button onClick={() => update({ ...noFilters(), mine: false })}>Search all deals</Button>}
    />
  ) : hasFilters ? (
    <EmptyState title="No deals match these filters" description="Try removing a filter." action={<Button onClick={reset}>Clear filters</Button>} />
  ) : state.mine ? (
    <EmptyState title="No deals are assigned to you yet" description="Deals where you're the AE or SDR show up here." action={<Button onClick={() => update({ mine: false })}>Show all deals</Button>} />
  ) : (
    <EmptyState title="No deals yet" description="Create the first one, or convert a prospect who booked a meeting." action={<Button onClick={() => setCreating({})}>New deal</Button>} />
  );

  return (
    <Page className="relative h-full" data-tour="pipeline-page">
      <PageHeader
        icon={
          <IconMark>
            <KanbanSquare />
          </IconMark>
        }
        title={workspace === "partner" ? "Partner pipeline" : "Pipeline"}
        meta={items ? formatNumber(total) : undefined}
        actions={
          <>
            <Segmented
              label="View"
              options={[
                { value: "board", label: "Board" },
                { value: "table", label: "Table" },
              ]}
              value={state.view}
              onChange={(view) => update({ view: view as "board" | "table" })}
            />
            <Button size="sm" disabled={!total} onClick={() => downloadCsv(datedFilename("pipeline-deals-visible"), dealsCsv(items ?? [], options))}>
              <Download /> <span className="max-sm:hidden">Export</span>
            </Button>
            <Button variant="primary" size="sm" onClick={() => setCreating({})}>
              <Plus /> New deal
            </Button>
          </>
        }
      />
      <DealsToolbar state={state} update={update} reset={reset} hasFilters={hasFilters} options={options} team={team} onOpenSearch={openSearch} />
      {state.plan ? (
        <div className="px-4 pt-3 md:px-6">
          <PlanFilterChip filter={state.plan} labels={DEAL_LISTS} who={team?.find((member) => member.id === state.plan?.user)?.name} total={items ? total : undefined} noun="deal" onClear={() => update({ plan: null })} />
        </div>
      ) : null}
      {state.drill ? (
        <div className="px-4 pt-3 md:px-6">
          <DrillFilterChip filter={state.drill} total={items ? total : undefined} onClear={() => update({ drill: null })} />
        </div>
      ) : null}
      <PipelineSummary
        workspace={workspace}
        summary={deals.data?.summary}
        visibleCards={options?.visible_cards}
        state={state}
        update={update}
        actions={
          <>
            {total ? (
              <Button size="sm" variant="ghost" onClick={() => setSelected(selected.size === total ? new Set() : new Set(items?.map((deal) => deal.id)))}>
                {selected.size === total ? "Clear selection" : `Select all ${formatNumber(total)}`}
              </Button>
            ) : null}
            {state.view === "table" ? <SortMenu options={DEAL_SORTS} value={state.sort} onChange={(sort) => update({ sort })} /> : null}
          </>
        }
      />
      {deals.error && !items ? (
        <ErrorState title="The pipeline didn't load" action={<Button onClick={() => void deals.refetch()}>Retry</Button>} />
      ) : state.view === "board" ? (
        items && items.length === 0 ? (
          <div className="flex flex-1 items-center justify-center p-6">{empty}</div>
        ) : (
          <PipelineBoard
            deals={items}
            options={options}
            onlyStages={state.stage}
            now={now}
            selected={selected}
            activeId={peek.peekId}
            onSelect={toggle}
            onOpen={open}
            onMove={(deal, to) => setMove({ deal, to })}
            onCreate={(stage) => setCreating({ stage })}
          />
        )
      ) : (
        <>
          <DealsTable
            deals={pageRows}
            options={options}
            sort={state.sort}
            onSort={(sort) => update({ sort })}
            now={now}
            isLoading={deals.isLoading || !me}
            error={deals.error}
            onRetry={() => void deals.refetch()}
            onOpen={open}
            selection={{
              selected,
              onChange: (ids) => {
                const pageIds = new Set((pageRows ?? []).map((deal) => deal.id));
                setSelected(new Set([...[...selected].filter((id) => !pageIds.has(id)), ...ids]));
              },
            }}
            empty={empty}
          />
          <Pagination total={total} limit={TABLE_PAGE} offset={page * TABLE_PAGE} onOffsetChange={(offset) => setPage(Math.floor(offset / TABLE_PAGE))} />
        </>
      )}
      {peek.peekId ? (
        <DealPeek dealId={peek.peekId} position={peek.position} pipeline={peek.pipeline} options={options} team={team} onStep={peek.step} onClose={peek.close} />
      ) : null}
      <DealBulkBar selected={chosen} options={options} team={team} onClear={() => setSelected(new Set())} />
      <StageMoveDialog move={move} options={options} onClose={() => setMove(null)} />
      {creating || fromLink ? <NewDealDialog open onOpenChange={(next) => !next && closeCreate()} options={options} team={team} me={me} stage={creating?.stage} /> : null}
    </Page>
  );
}

export default DealsPage;

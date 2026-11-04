import { keepPreviousData } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { approveSourcedAccounts, ignoreSourcedAccounts, routeSourcedAccountsToPartnerships, useGetSourcingQueueFacets, useListSourcingQueue } from "@/shared/api/generated/sourcing/sourcing";
import type { ListSourcingQueueSection, MotionOverview, QueueRow } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { pickColumns, resolveColumns, type ColumnLayout } from "@/shared/lib/columns";
import { useCan, useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { Button, ColumnChooser, DataTable, EmptyState, Pagination } from "@/shared/ui";
import { canMarkNotAFit, NotAFitDialog } from "@/features/accounts/NotAFitDialog";
import { AccountAccordion } from "./AccountAccordion";
import { canReview, verdictTint } from "./evidence";
import { QUEUE_COLUMN_OPTIONS, queueColumns } from "./queueColumns";
import { queueFiltersFrom } from "./queueFilters";
import type { IgnoreChoice, ReviewAction } from "./QueueRowActions";
import { QueueToolbar } from "./QueueToolbar";
import { CommentDialog, IgnoreDialog } from "./ReviewDialogs";
import { reportError, reportResult, useRefreshSourcing } from "./useRefreshSourcing";
import { useQueueKeyboard } from "./useQueueKeyboard";

const PAGE = 50;
const rowElement = (id: string) => document.querySelector(`tr[data-row-id="${id}"]`);

/** One motion's accounts waiting for review: scan the rows, open the evidence in place, decide. */
export function ResearchQueue({ section, motion, ignoreDefaults }: { section: ListSourcingQueueSection; motion: MotionOverview["motion"]; ignoreDefaults: Record<string, string> }) {
  const [params] = useSearchParams();
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [dialog, setDialog] = useState<{ kind: "ignore" | "comment"; ids: string[]; reason?: IgnoreChoice } | null>(null);
  const [notAFit, setNotAFit] = useState(false);
  const { data: me } = useMe();
  const [busy, setBusy] = useState(false);
  const [layout, setLayout] = usePreference<ColumnLayout | null>("sourcing.columns", null);
  const refresh = useRefreshSourcing();
  const filters = queueFiltersFrom(params);
  const filterKey = JSON.stringify(filters);
  useEffect(() => {
    setOffset(0);
    setSelected(new Set());
    setOpen(null);
  }, [filterKey, motion]);
  const query = useListSourcingQueue({ section, motion, limit: PAGE, offset, ...filters }, { query: { placeholderData: keepPreviousData, refetchInterval: 60_000 } });
  const facets = useGetSourcingQueueFacets({ section, motion, show_test: filters.show_test });
  const rows = useMemo(() => query.data?.items ?? [], [query.data]);
  const clear = useCallback(() => setSelected(new Set()), []);

  const approve = useCallback(
    async (ids: string[]) => {
      setBusy(true);
      try {
        reportResult(await approveSourcedAccounts({ ids }), (count) => `Approved ${count === 1 ? "1 account" : `${count} accounts`}. It's in the Account Backlog now.`);
        clear();
        setOpen((current) => (current && ids.includes(current) ? null : current));
        refresh();
      } catch (error) {
        reportError(error, "Couldn't approve that");
      } finally {
        setBusy(false);
      }
    },
    [clear, refresh],
  );
  const mayRoute = useCan("partner_workspace");
  const routeToPartnerships = useCallback(
    async (id: string) => {
      try {
        reportResult(await routeSourcedAccountsToPartnerships({ ids: [id] }), () => "Routed to Partnerships. It's in Partner sourcing for review now.");
        setOpen((current) => (current === id ? null : current));
        refresh();
      } catch (error) {
        reportError(error, "Couldn't route that");
      }
    },
    [refresh],
  );
  const onRoute = useMemo(() => (section === "sales" && mayRoute ? (id: string) => void routeToPartnerships(id) : undefined), [mayRoute, routeToPartnerships, section]);
  const act = useCallback(
    (action: ReviewAction, id: string) => {
      if (action === "approve") void approve([id]);
      else setDialog({ kind: action, ids: [id] });
    },
    [approve],
  );
  const toggle = useCallback((id: string) => setOpen((current) => (current === id ? null : id)), []);
  const reviewable = useCallback((id: string) => rows.some((row) => row.id === id && canReview(row)), [rows]);
  const { cursor, setCursor } = useQueueKeyboard({ ids: rows.map((row) => row.id), openId: open, onToggle: toggle, onAction: act, reviewable });

  // Opening a row closes the last one, which can pull this one out of view.
  useEffect(() => {
    if (open) rowElement(open)?.scrollIntoView?.({ block: "start" });
  }, [open]);
  useEffect(() => {
    if (cursor) rowElement(cursor)?.scrollIntoView?.({ block: "nearest" });
  }, [cursor]);

  const resolved = useMemo(() => resolveColumns(QUEUE_COLUMN_OPTIONS, layout), [layout]);
  const columns = useMemo(
    () => pickColumns(queueColumns({ openId: open, onToggle: toggle, onAction: act, onIgnore: (id, reason) => setDialog({ kind: "ignore", ids: [id], reason }), onRoute }), resolved),
    [act, onRoute, open, resolved, toggle],
  );
  const ids = [...selected];
  return (
    <>
      <QueueToolbar facets={facets.data} columnChooser={<ColumnChooser columns={resolved} onChange={setLayout} />} />
      <DataTable<QueueRow>
        className="flex-1"
        columns={columns}
        rows={query.data?.items}
        getRowId={(row) => row.id}
        isLoading={query.isLoading}
        error={query.error}
        onRetry={() => query.refetch()}
        onRowClick={(row) => {
          setCursor(row.id);
          toggle(row.id);
        }}
        rowClassName={(row) => cn("scroll-mt-8", verdictTint(row.verdict), cursor === row.id && "outline outline-2 -outline-offset-2 outline-ring")}
        renderExpanded={(row) => (row.id === open ? <AccountAccordion accountId={row.id} onAction={act} /> : null)}
        selection={{ selected, onChange: setSelected }}
        empty={<EmptyState title="Nothing waiting for review" description="Accounts appear here when a research run finishes." />}
      />
      <Pagination total={query.data?.total ?? 0} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
      {ids.length ? (
        <div role="toolbar" aria-label="Bulk actions" className="fixed bottom-5 left-1/2 z-[250] flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-1 overflow-x-auto rounded-xl border border-line bg-surface-floating p-1.5 pl-3 text-sm shadow-modal">
          <span className="mr-1.5 font-medium whitespace-nowrap tabular-nums">{ids.length} selected</span>
          <Button size="sm" variant="primary" disabled={busy} onClick={() => void approve(ids)}>
            Approve
          </Button>
          <Button size="sm" onClick={() => setDialog({ kind: "ignore", ids })}>
            Ignore
          </Button>
          <Button size="sm" onClick={() => setDialog({ kind: "comment", ids })}>
            Comment
          </Button>
          {canMarkNotAFit(me) && section === "sales" ? (
            <Button size="sm" onClick={() => setNotAFit(true)}>
              Not a fit
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" onClick={clear}>
            Clear
          </Button>
        </div>
      ) : null}
      <IgnoreDialog ids={dialog?.kind === "ignore" ? dialog.ids : []} initialReason={dialog?.reason} defaults={ignoreDefaults} onClose={() => setDialog(null)} onDone={clear} />
      <CommentDialog ids={dialog?.kind === "comment" ? dialog.ids : []} onClose={() => setDialog(null)} onDone={clear} />
      {/* Spec 51.5: each row closes as Ignored, not a fit; an account already in the CRM is also parked with its prospects rejected. */}
      {notAFit ? (
      <NotAFitDialog
        open
        accountIds={(query.data?.items ?? []).filter((row) => selected.has(row.id) && row.company_id).map((row) => row.company_id as string)}
        count={ids.length}
        onClose={() => setNotAFit(false)}
        onDone={clear}
        also={async (reason) => void (await ignoreSourcedAccounts({ ids, reason: "not_a_fit", comment: reason }))}
      />
      ) : null}
    </>
  );
}

import { keepPreviousData } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { AlertTriangle, CalendarClock } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { useGetSourcingBacklogOverview, useListSourcingBacklog } from "@/shared/api/generated/sourcing/sourcing";
import type { BacklogRow, ListSourcingBacklogParams, ListSourcingBacklogSection } from "@/shared/api/generated/model";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Badge, Button, DataTable, EmptyState, ErrorState, Pagination, SearchInput, Segmented, Select, Skeleton, Tag, Toolbar } from "@/shared/ui";
import { canMarkNotAFit, NotAFitDialog } from "@/features/accounts/NotAFitDialog";
import { AccountPanel } from "./AccountPanel";
import { ActionItemsCard, AssignButton, AssignSdrButton, BacklogRowActions, SetAsideDialog, type SetAside } from "./BacklogActions";
import { ContactsCell, ThinAccountsCard } from "./BacklogContacts";
import { LinkedText } from "./LinkedText";
import { tierColor } from "./runLabels";
import { RequalifyTag } from "./RequalifyTag";
import { UnderwayOwners } from "./UnderwayOwners";

const PAGE = 50;
type View = NonNullable<ListSourcingBacklogParams["view"]>;
type Sort = NonNullable<ListSourcingBacklogParams["sort"]>;
const NONE = <span className="text-fg-subtle">—</span>;

const COLUMNS: ColumnDef<BacklogRow, unknown>[] = [
  {
    id: "company",
    header: "Company",
    meta: { sticky: true, className: "min-w-44" },
    cell: ({ row }) => (
      <div className="min-w-0">
        <span className="block truncate font-medium text-fg">{row.original.company_name}</span>
        <span className="mt-0.5 flex flex-wrap gap-1 empty:hidden">
          {row.original.high_intent ? <Badge tone="danger">High intent</Badge> : null}
          {row.original.returning ? <Tag color="teal">Returning</Tag> : null}
          {row.original.prospecting_underway ? <Tag color="blue">Prospecting underway</Tag> : null}
          <RequalifyTag tag={row.original.requalify} />
        </span>
      </div>
    ),
  },
  { id: "contacts", header: "Contacts", cell: ({ row }) => <ContactsCell row={row.original} tour={`backlog-contacts-${row.index}`} /> },
  { id: "motion", header: "Motion", cell: ({ row }) => row.original.motion },
  { id: "tier", header: "Tier", cell: ({ row }) => (row.original.tier ? <Tag color={tierColor(row.original.tier)}>{row.original.tier}</Tag> : NONE) },
  { id: "icp_fit", header: "ICP fit", cell: ({ row }) => (row.original.icp_fit === null ? NONE : <span className="tabular-nums">{row.original.icp_fit}/10</span>) },
  { id: "intent", header: "Intent", cell: ({ row }) => (row.original.intent === null ? NONE : <span className="tabular-nums">{row.original.intent}/10</span>) },
  { id: "trend", header: "Trend", cell: ({ row }) => row.original.intent_trend ?? NONE },
  {
    id: "signals",
    header: "Latest signals",
    cell: ({ row }) =>
      row.original.latest_signals.length ? (
        <span className="flex max-w-44 flex-col">
          {row.original.latest_signals.map((signal, index) => (
            <LinkedText key={index} text={signal} className="truncate" />
          ))}
        </span>
      ) : (
        NONE
      ),
  },
  { id: "days", header: "Days", cell: ({ row }) => (row.original.days_in_backlog === null ? NONE : <span className="tabular-nums">{row.original.days_in_backlog}</span>) },
  {
    id: "owner",
    header: "AE",
    cell: ({ row }) =>
      row.original.prospecting_underway ? <UnderwayOwners row={row.original} /> : row.original.assigned_ae?.name ?? (row.original.suggested_ae ? <span className="text-fg-muted">Suggested: {row.original.suggested_ae.name}</span> : NONE),
  },
  {
    id: "sdr",
    header: "SDR",
    cell: ({ row }) => row.original.assigned_sdr?.name ?? (row.original.suggested_sdr ? <span className="text-fg-muted">Suggested: {row.original.suggested_sdr.name}</span> : NONE),
  },
  {
    id: "note",
    header: "Note",
    cell: ({ row }) =>
      row.original.snoozed_until ? `Until ${formatDay(row.original.snoozed_until)}` : row.original.dismissed_reason ? <span className="block max-w-56 truncate" title={row.original.dismissed_reason}>{row.original.dismissed_reason}</span> : NONE,
  },
];

/** Approved accounts waiting for an AE: what's hot now, and everything to share out when the quarter turns. */
export function BacklogTab({ section }: { section: ListSourcingBacklogSection }) {
  const [view, setView] = useState<View>("unassigned");
  const [sort, setSort] = useState<Sort>("rank");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [aside, setAside] = useState<{ ids: string[]; kind: SetAside; name?: string } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [notAFit, setNotAFit] = useState(false);
  const { data: me } = useMe();
  const overview = useGetSourcingBacklogOverview({ section }, { query: { refetchInterval: 60_000 } });
  const list = useListSourcingBacklog({ section, view, sort, q: q.trim() || undefined, limit: PAGE, offset }, { query: { placeholderData: keepPreviousData, refetchInterval: 60_000 } });
  useEffect(() => {
    setOffset(0);
    setSelected(new Set());
  }, [view, sort, q, section]);
  const ids = useMemo(() => [...selected], [selected]);
  const clear = () => setSelected(new Set());
  const workable = view === "unassigned" || view === "snoozed";
  const columns = useMemo<ColumnDef<BacklogRow, unknown>[]>(() => {
    if (!workable) return COLUMNS;
    // Nothing unassigned has a note, and that width keeps the suggested AE on screen beside the buttons.
    const shown = view === "unassigned" ? COLUMNS.filter((column) => column.id !== "note") : COLUMNS;
    const unselect = (id: string) => setSelected((before) => new Set([...before].filter((other) => other !== id)));
    return [
      ...shown,
      {
        id: "actions",
        header: "Actions",
        meta: { stickyEnd: true },
        cell: ({ row: { original: row, index } }) => (
          <BacklogRowActions id={row.id} suggestedSdr={row.suggested_sdr} tour={`backlog-assign-sdr-${index}`} partnerFirst={section === "partner"} onDone={() => unselect(row.id)} onSetAside={(kind) => setAside({ ids: [row.id], kind, name: row.company_name })} />
        ),
      },
    ];
  }, [view, workable, section]);
  if (overview.isLoading) return <Skeleton className="m-6 h-64" />;
  if (overview.error || !overview.data) return <ErrorState title="The backlog didn't load" />;
  const data = overview.data;
  // The whole tab scrolls, so the cards above the table can be as tall as they like and the table is still reachable (Annie, 5 Nov 2026).
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto" data-tour="backlog-scroll">
      <ActionItemsCard items={data.action_items} />
      <ThinAccountsCard items={data.thin_accounts ?? []} onOpen={setOpen} />
      {data.window.open ? (
        <p role="status" className="mx-4 mt-3 flex items-center gap-2 rounded-md bg-tag-blue-bg px-3 py-2 text-xs text-tag-blue-fg md:mx-6">
          <CalendarClock aria-hidden className="size-4 shrink-0" />
          {data.window.quarter} ends {formatDay(data.window.closes_on)}. Time to assign the backlog: the list below is ranked by fit and intent.
        </p>
      ) : null}
      {data.below_floor ? (
        <p role="status" className="mx-4 mt-3 flex items-center gap-2 rounded-md bg-tag-amber-bg px-3 py-2 text-xs text-tag-amber-fg md:mx-6">
          <AlertTriangle aria-hidden className="size-4 shrink-0" />
          {formatNumber(data.unassigned)} unassigned, below the floor of {formatNumber(data.floor)}.
        </p>
      ) : null}
      <Toolbar className="mt-3 border-t">
        <Segmented
          label="Backlog view"
          value={view}
          onChange={setView}
          options={[
            { value: "unassigned", label: `Unassigned ${formatNumber(data.unassigned)}` },
            { value: "snoozed", label: `Snoozed ${formatNumber(data.snoozed)}` },
            { value: "assigned", label: `Assigned ${formatNumber(data.assigned)}` },
            { value: "dismissed", label: `Dismissed ${formatNumber(data.dismissed)}` },
          ]}
          className="max-w-full overflow-x-auto"
        />
        <SearchInput value={q} onChange={setQ} placeholder="Company or domain" aria-label="Search the backlog" className="w-full sm:w-56" />
        <Select aria-label="Sort" value={sort} onChange={(event) => setSort(event.target.value as Sort)} className="w-auto">
          <option value="rank">Fit and intent</option>
          <option value="oldest">Longest waiting</option>
          <option value="company">Company</option>
        </Select>
      </Toolbar>
      <div className="max-h-[75vh] min-h-[28rem] shrink-0 overflow-auto">
        <DataTable<BacklogRow>
          columns={columns}
          rows={list.data?.items}
          getRowId={(row) => row.id}
          isLoading={list.isLoading}
          error={list.error}
          onRetry={() => list.refetch()}
          onRowClick={(row) => setOpen(row.id)}
          selection={workable ? { selected, onChange: setSelected } : undefined}
          empty={<EmptyState title="Nothing here" description={view === "unassigned" ? "Approved accounts wait here for an AE and an SDR." : "Accounts move here as they're worked."} />}
        />
      </div>
      <Pagination total={list.data?.total ?? 0} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
      {ids.length ? (
        <div role="toolbar" aria-label="Bulk actions" className="fixed bottom-5 left-1/2 z-[250] flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-1 overflow-x-auto rounded-xl border border-line bg-surface-floating p-1.5 pl-3 text-sm shadow-modal">
          <span className="mr-1.5 font-medium whitespace-nowrap tabular-nums">{ids.length} selected</span>
          <AssignButton ids={ids} label="Assign to AE" variant="primary" partnerFirst={section === "partner"} onDone={clear} />
          <AssignSdrButton ids={ids} partnerFirst={section === "partner"} onDone={clear} />
          <Button size="sm" onClick={() => setAside({ ids, kind: "snooze" })}>
            Snooze
          </Button>
          <Button size="sm" onClick={() => setAside({ ids, kind: "dismiss" })}>
            Dismiss
          </Button>
          {canMarkNotAFit(me) ? (
            <Button size="sm" onClick={() => setNotAFit(true)}>
              Not a fit
            </Button>
          ) : null}
          <Button size="sm" variant="ghost" onClick={clear}>
            Clear
          </Button>
        </div>
      ) : null}
      <SetAsideDialog ids={aside?.ids ?? []} name={aside?.name} kind={aside?.kind ?? null} onClose={() => setAside(null)} onDone={() => setSelected((before) => new Set([...before].filter((id) => !aside?.ids.includes(id))))} />
      {notAFit ? <NotAFitDialog open accountIds={(list.data?.items ?? []).filter((row) => selected.has(row.id) && row.company_id).map((row) => row.company_id as string)} count={ids.length} onClose={() => setNotAFit(false)} onDone={clear} /> : null}
      <AccountPanel accountId={open} onClose={() => setOpen(null)} />
    </div>
  );
}

import { keepPreviousData } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { AlertTriangle, CalendarClock, Flame } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { assignSourcedAccounts, dismissSourcedAccounts, snoozeSourcedAccounts, useGetSourcingBacklogOverview, useListSourcingBacklog } from "@/shared/api/generated/sourcing/sourcing";
import type { ActionItem, BacklogRow, ListSourcingBacklogParams, ListSourcingBacklogSection, ReviewResult } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { Badge, Button, Card, DataTable, Dialog, EmptyState, ErrorState, Field, Input, Pagination, PersonPicker, Popover, PopoverContent, PopoverTrigger, SearchInput, Segmented, Select, Skeleton, Tag, Textarea, Toolbar } from "@/shared/ui";
import { AccountPanel } from "./AccountPanel";
import { LinkedText } from "./LinkedText";
import { tierColor } from "./runLabels";
import { reportError, reportResult, useRefreshSourcing } from "./useRefreshSourcing";

const PAGE = 50;
const FIVE_MINUTES = 5 * 60_000;
type View = NonNullable<ListSourcingBacklogParams["view"]>;
type Sort = NonNullable<ListSourcingBacklogParams["sort"]>;
const NONE = <span className="text-fg-subtle">—</span>;

function tomorrow(): string {
  const day = new Date();
  day.setDate(day.getDate() + 1);
  return day.toISOString().slice(0, 10);
}

function plural(count: number): string {
  return count === 1 ? "1 account" : `${formatNumber(count)} accounts`;
}

const COLUMNS: ColumnDef<BacklogRow, unknown>[] = [
  {
    id: "company",
    header: "Company",
    meta: { sticky: true, className: "min-w-52" },
    cell: ({ row }) => (
      <div className="min-w-0">
        <span className="block truncate font-medium text-fg">{row.original.company_name}</span>
        <span className="mt-0.5 flex flex-wrap gap-1 empty:hidden">
          {row.original.high_intent ? <Badge tone="danger">High intent</Badge> : null}
          {row.original.returning ? <Tag color="teal">Returning</Tag> : null}
        </span>
      </div>
    ),
  },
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
        <span className="flex max-w-64 flex-col">
          {row.original.latest_signals.map((signal, index) => (
            <LinkedText key={index} text={signal} className="truncate" />
          ))}
        </span>
      ) : (
        NONE
      ),
  },
  { id: "days", header: "Days in backlog", cell: ({ row }) => (row.original.days_in_backlog === null ? NONE : <span className="tabular-nums">{row.original.days_in_backlog}</span>) },
  {
    id: "owner",
    header: "AE",
    cell: ({ row }) => row.original.assigned_ae?.name ?? (row.original.suggested_ae ? <span className="text-fg-muted">Suggested: {row.original.suggested_ae.name}</span> : NONE),
  },
  {
    id: "note",
    header: "Note",
    cell: ({ row }) =>
      row.original.snoozed_until ? `Until ${formatDay(row.original.snoozed_until)}` : row.original.dismissed_reason ? <span className="block max-w-56 truncate" title={row.original.dismissed_reason}>{row.original.dismissed_reason}</span> : NONE,
  },
];

function AssignButton({ ids, label, variant, onDone }: { ids: string[]; label: string; variant?: "primary"; onDone: () => void }) {
  const { data: team } = useListTeamMembers({ query: { staleTime: FIVE_MINUTES } });
  const refresh = useRefreshSourcing();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const assign = async (aeId: string | null) => {
    setOpen(false);
    if (!aeId) return;
    setBusy(true);
    try {
      const name = team?.find((member) => member.id === aeId)?.name ?? "The AE";
      reportResult(await assignSourcedAccounts({ ids, ae_id: aeId }), (count) => `${name} now has ${plural(count)}`);
      onDone();
      refresh();
    } catch (error) {
      reportError(error, "Couldn't assign that");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="sm" variant={variant} disabled={busy}>
          {label}
        </Button>
      </PopoverTrigger>
      <PopoverContent side="top" className="w-60">
        <PersonPicker people={team} preferRole="ae" allowUnassigned={false} onPick={assign} />
      </PopoverContent>
    </Popover>
  );
}

/** Snooze or dismiss, the two that need a word from the person. */
function SetAsideDialog({ ids, kind, onClose, onDone }: { ids: string[]; kind: "snooze" | "dismiss" | null; onClose: () => void; onDone: () => void }) {
  const refresh = useRefreshSourcing();
  const [until, setUntil] = useState("");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    setUntil("");
    setReason("");
  }, [kind]);
  const save = async () => {
    setSaving(true);
    try {
      const result: ReviewResult = kind === "snooze" ? await snoozeSourcedAccounts({ ids, until }) : await dismissSourcedAccounts({ ids, reason });
      reportResult(result, (count) => `${kind === "snooze" ? "Snoozed" : "Dismissed"} ${plural(count)}`);
      onDone();
      refresh();
      onClose();
    } catch (error) {
      reportError(error, "That didn't go through");
    } finally {
      setSaving(false);
    }
  };
  const ready = kind === "snooze" ? Boolean(until) : Boolean(reason.trim());
  return (
    <Dialog
      open={kind !== null}
      onOpenChange={(open) => !open && onClose()}
      title={kind === "snooze" ? `Snooze ${plural(ids.length)}` : `Dismiss ${plural(ids.length)}`}
      description={kind === "snooze" ? "They come back to the backlog on this day." : "They leave the backlog and stay out of research."}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={saving || !ready} onClick={save}>
            {kind === "snooze" ? "Snooze" : "Dismiss"}
          </Button>
        </>
      }
    >
      {kind === "snooze" ? (
        <Field label="Until">
          <Input type="date" min={tomorrow()} value={until} onChange={(event) => setUntil(event.target.value)} />
        </Field>
      ) : (
        <Field label="Why?">
          <Textarea rows={3} value={reason} onChange={(event) => setReason(event.target.value)} />
        </Field>
      )}
    </Dialog>
  );
}

/** Hot accounts nobody owns: the one thing on this tab that shouldn't wait for the quarter. */
function ActionItemsCard({ items }: { items: ActionItem[] }) {
  const [aside, setAside] = useState<{ id: string; kind: "snooze" | "dismiss" } | null>(null);
  if (!items.length) return null;
  return (
    <Card className="mx-4 mt-3 border-tag-red-fg/30 md:mx-6">
      <h2 className="flex items-center gap-2 border-b border-line-subtle px-4 py-2.5 text-sm font-medium text-fg">
        <Flame aria-hidden className="size-4 text-danger" /> Needs an owner on priority <Tag className="tabular-nums">{items.length}</Tag>
      </h2>
      <ul className="divide-y divide-line-subtle">
        {items.map((item) => (
          <li key={item.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5">
            <div className="min-w-0 flex-1 basis-64">
              <p className="truncate text-sm font-medium text-fg">
                {item.company_name} <span className="font-normal text-fg-muted">{item.domain}</span>
              </p>
              <p className="text-xs break-words text-fg-muted">
                {item.trigger}
                {item.why_now ? `: ${item.why_now}` : ""}
                {item.evidence_url ? (
                  <>
                    {" · "}
                    <a href={item.evidence_url} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline">
                      Evidence
                    </a>
                  </>
                ) : null}
                {item.suggested_ae ? ` · Suggested: ${item.suggested_ae.name}` : ""}
              </p>
            </div>
            <div className="flex items-center gap-1">
              <AssignButton ids={[item.id]} label="Assign to AE" variant="primary" onDone={() => undefined} />
              <Button size="sm" variant="ghost" onClick={() => setAside({ id: item.id, kind: "snooze" })}>
                Snooze
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setAside({ id: item.id, kind: "dismiss" })}>
                Dismiss
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <SetAsideDialog ids={aside ? [aside.id] : []} kind={aside?.kind ?? null} onClose={() => setAside(null)} onDone={() => undefined} />
    </Card>
  );
}

/** Approved accounts waiting for an AE: what's hot now, and everything to share out when the quarter turns. */
export function BacklogTab({ section }: { section: ListSourcingBacklogSection }) {
  const [view, setView] = useState<View>("unassigned");
  const [sort, setSort] = useState<Sort>("rank");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [aside, setAside] = useState<"snooze" | "dismiss" | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const overview = useGetSourcingBacklogOverview({ section }, { query: { refetchInterval: 60_000 } });
  const list = useListSourcingBacklog({ section, view, sort, q: q.trim() || undefined, limit: PAGE, offset }, { query: { placeholderData: keepPreviousData, refetchInterval: 60_000 } });
  useEffect(() => {
    setOffset(0);
    setSelected(new Set());
  }, [view, sort, q, section]);
  const ids = useMemo(() => [...selected], [selected]);
  const clear = () => setSelected(new Set());
  if (overview.isLoading) return <Skeleton className="m-6 h-64" />;
  if (overview.error || !overview.data) return <ErrorState title="The backlog didn't load" />;
  const data = overview.data;
  const workable = view === "unassigned" || view === "snoozed";
  return (
    <>
      <ActionItemsCard items={data.action_items} />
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
      <div className="min-h-0 flex-1 overflow-auto">
        <DataTable<BacklogRow>
          columns={COLUMNS}
          rows={list.data?.items}
          getRowId={(row) => row.id}
          isLoading={list.isLoading}
          error={list.error}
          onRetry={() => list.refetch()}
          onRowClick={(row) => setOpen(row.id)}
          selection={workable ? { selected, onChange: setSelected } : undefined}
          empty={<EmptyState title="Nothing here" description={view === "unassigned" ? "Approved accounts wait here for an AE." : "Accounts move here as they're worked."} />}
        />
      </div>
      <Pagination total={list.data?.total ?? 0} limit={PAGE} offset={offset} onOffsetChange={setOffset} />
      {ids.length ? (
        <div role="toolbar" aria-label="Bulk actions" className="fixed bottom-5 left-1/2 z-[250] flex max-w-[calc(100vw-1.5rem)] -translate-x-1/2 items-center gap-1 overflow-x-auto rounded-xl border border-line bg-surface-floating p-1.5 pl-3 text-sm shadow-modal">
          <span className="mr-1.5 font-medium whitespace-nowrap tabular-nums">{ids.length} selected</span>
          <AssignButton ids={ids} label="Assign to AE" variant="primary" onDone={clear} />
          <Button size="sm" onClick={() => setAside("snooze")}>
            Snooze
          </Button>
          <Button size="sm" onClick={() => setAside("dismiss")}>
            Dismiss
          </Button>
          <Button size="sm" variant="ghost" onClick={clear}>
            Clear
          </Button>
        </div>
      ) : null}
      <SetAsideDialog ids={ids} kind={aside} onClose={() => setAside(null)} onDone={clear} />
      <AccountPanel accountId={open} ignoreDefaults={{}} onClose={() => setOpen(null)} />
    </>
  );
}

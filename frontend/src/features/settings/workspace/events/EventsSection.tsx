import type { ColumnDef } from "@tanstack/react-table";
import { useQueryClient } from "@tanstack/react-query";
import { CalendarDays, ChevronDown, ChevronRight, Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { deleteCrmEvent, getListCrmEventsQueryKey, saveEventSettings, sweepCrmEvent, useListCrmEvents } from "@/shared/api/generated/events/events";
import type { EventRow, EventsOverview } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDay, formatRelative } from "@/shared/lib/format";
import { Badge, Button, DataTable, Dialog, ErrorState, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { meCan } from "@/shared/session/can";
import { EventApprovalsCard } from "./EventApprovalsCard";
import { EventDialog } from "./EventDialog";
import { EventParticipants } from "./EventParticipants";
import { FitThresholdsCard } from "./FitThresholdsCard";
import { OverdueEscalationCard } from "./OverdueEscalationCard";
import { OwnerRouting } from "./OwnerRouting";

const NONE = <span className="text-fg-subtle">—</span>;

function whenOf(event: EventRow): string | null {
  if (!event.date_start) return null;
  return event.date_end && event.date_end !== event.date_start ? `${formatDay(event.date_start)} to ${formatDay(event.date_end)}` : formatDay(event.date_start);
}

function LastSweep({ event }: { event: EventRow }) {
  if (event.sweeping) return <Badge tone="info">Sweeping</Badge>;
  if (event.last_run_status === "failed") return <span title={event.last_run_error ?? undefined}><Badge tone="danger">Failed</Badge></span>;
  return event.last_swept_at ? <span className="text-fg-muted">{formatRelative(event.last_swept_at)}</span> : <span className="text-fg-subtle">Never</span>;
}

/** The events we watch: who's going, what's been found, and the matches a person needs to look at. */
export function EventsSection({ canEdit, me }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useListCrmEvents({ query: { refetchInterval: 30_000 } });
  const [open, setOpen] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ event: EventRow | null } | null>(null);
  const [removing, setRemoving] = useState<EventRow | null>(null);
  const [busy, setBusy] = useState(false);
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !query.data) return <ErrorState title="Events didn't load" />;
  const view = query.data;
  const editable = canEdit && view.can_edit;
  const onSaved = (next: EventsOverview) => queryClient.setQueryData(getListCrmEventsQueryKey(), next);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getListCrmEventsQueryKey() });
  const act = async (work: () => Promise<unknown>, fallback: string) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(false);
    }
  };
  const columns: ColumnDef<EventRow, unknown>[] = [
    {
      id: "name",
      header: "Event",
      meta: { className: "min-w-56" },
      cell: ({ row: { original: event } }) => (
        <div className="flex min-w-0 items-start gap-1.5">
          <button type="button" aria-label={open === event.id ? "Hide who's taking part" : "Show who's taking part"} aria-expanded={open === event.id} className="mt-0.5 rounded-sm text-fg-muted hover:text-fg" onClick={() => setOpen(open === event.id ? null : event.id)}>
            {open === event.id ? <ChevronDown aria-hidden className="size-4" /> : <ChevronRight aria-hidden className="size-4" />}
          </button>
          <div className="min-w-0">
            <p className="font-medium break-words text-fg"><Link to={`/events/${event.id}`} className="hover:underline" title="Open the event page">{event.name}</Link></p>
            <p className="text-xs break-words text-fg-muted">
              {[event.location, event.website ? null : "No website yet"].filter(Boolean).join(" · ")}
              {event.website ? (
                <a href={event.website} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline" onClick={(click) => click.stopPropagation()}>
                  {event.location ? " · " : ""}Website
                </a>
              ) : null}
            </p>
          </div>
        </div>
      ),
    },
    { id: "when", header: "When", cell: ({ row }) => <span className="whitespace-nowrap">{whenOf(row.original) ?? <span className="text-fg-subtle">No date yet</span>}</span> },
    {
      id: "going",
      header: "Beacon going",
      cell: ({ row: { original: event } }) => (event.beacon_attending ? <span className="block max-w-48 truncate">{(event.beacon_people ?? []).map((person) => person.name).join(", ") || "Nobody named"}</span> : NONE),
    },
    {
      id: "found",
      header: "Found",
      cell: ({ row: { original: event } }) => (
        <span className="flex items-center gap-1.5 whitespace-nowrap tabular-nums">
          {event.confirmed_count}
          {event.unconfirmed_count ? <Tag color="amber">{event.unconfirmed_count} to confirm</Tag> : null}
        </span>
      ),
    },
    { id: "swept", header: "Last sweep", cell: ({ row }) => <LastSweep event={row.original} /> },
    ...(editable
      ? [
          {
            id: "actions",
            header: "",
            meta: { stickyEnd: true },
            cell: ({ row: { original: event } }) => (
              <span className="flex items-center gap-1" data-row-action>
                <Button size="sm" disabled={busy || event.sweeping || !view.slot_ready} onClick={() => void act(async () => { await sweepCrmEvent(event.id); toast.success("Sweep queued. It starts within a minute."); await refresh(); }, "Couldn't start the sweep")}>
                  Sweep
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setEditing({ event })}>
                  Edit
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setRemoving(event)}>
                  Delete
                </Button>
              </span>
            ),
          } satisfies ColumnDef<EventRow, unknown>,
        ]
      : []),
  ];
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="Events"
        icon={<CalendarDays aria-hidden className="size-4 text-fg-muted" />}
        description="Studio looks for watched companies on each event's sponsor, exhibitor and speaker pages. A new match for an upcoming event gets the account checked, and the people going hear who's there 14 and 3 days before."
        actions={
          editable ? (
            <Button size="sm" variant="primary" onClick={() => setEditing({ event: null })}>
              <Plus aria-hidden className="size-3.5" /> Add event
            </Button>
          ) : null
        }
      >
        <SettingRow label="Weekly sweep" description={view.schedule_allowed ? "Every event in the next 120 days, once a week." : "Scheduled runs don't fire in this environment. Sweep still works."}>
          <Switch checked={view.weekly_enabled} disabled={!editable || busy} label={view.weekly_enabled ? "On" : "Off"} onChange={(weekly_enabled) => void act(async () => onSaved(await saveEventSettings({ weekly_enabled })), "Couldn't change the sweep")} />
        </SettingRow>
        <OwnerRouting editable={editable} />
        {!view.slot_ready ? <p className="px-4 py-2.5 text-sm text-fg-muted">The events.participation slot is off or has no webhook, so nothing can be swept. Set it in Agents & Workflows.</p> : !view.connected ? <p className="px-4 py-2.5 text-sm text-fg-muted">Agent Studio isn't connected, so sweeps will fail until its credentials are set.</p> : null}
      </SettingsCard>
      {/* Only people who set events up (admins) see the approval settings; Marketing and the rest never do. */}
      {editable && meCan(me, "manage_sourcing") ? <EventApprovalsCard /> : null}
      {editable && meCan(me, "manage_sourcing") ? <OverdueEscalationCard /> : null}
      {editable && meCan(me, "manage_sourcing") ? <FitThresholdsCard /> : null}
      <div className="min-w-0 overflow-hidden rounded-lg border border-line">
        <DataTable<EventRow>
          columns={columns}
          rows={view.items}
          getRowId={(event) => event.id}
          isLoading={false}
          onRowClick={(event) => setOpen(open === event.id ? null : event.id)}
          renderExpanded={(event) => (event.id === open ? <EventParticipants eventId={event.id} editable={editable} /> : null)}
          empty={<p className="px-4 py-3 text-sm text-fg-muted">No events yet.</p>}
        />
      </div>
      <EventDialog open={editing !== null} event={editing?.event ?? null} onClose={() => setEditing(null)} onSaved={onSaved} />
      <Dialog
        open={removing !== null}
        onOpenChange={(next) => !next && setRemoving(null)}
        title={removing ? `Delete ${removing.name}?` : "Delete event"}
        description="Everything found for it goes too. This can't be undone."
        footer={
          <>
            <Button variant="ghost" onClick={() => setRemoving(null)}>
              Cancel
            </Button>
            <Button variant="danger" disabled={busy} onClick={() => void act(async () => { if (removing) await deleteCrmEvent(removing.id); setRemoving(null); await refresh(); }, "Couldn't delete the event")}>
              Delete
            </Button>
          </>
        }
      >
        {null}
      </Dialog>
    </div>
  );
}

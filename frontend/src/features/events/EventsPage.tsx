import { CalendarDays, Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { createCrmEvent, getListCrmEventsQueryKey, useListCrmEvents } from "@/shared/api/generated/events/events";
import { isApiError } from "@/shared/api/http";
import { useQueryClient } from "@tanstack/react-query";
import { formatDay } from "@/shared/lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, IconMark, Input, Page, PageHeader, Select, Skeleton, toast } from "@/shared/ui";
import { money, TYPE_LABELS } from "./labels";

const STAGES = ["Proposed", "Qualified", "Quoted", "Approved", "Confirmed", "Done"];

/** Every event, by stage. Anyone can read it; people with "Create and edit events" add one. */
export default function EventsPage() {
  const queryClient = useQueryClient();
  const query = useListCrmEvents();
  const [name, setName] = useState("");
  const [type, setType] = useState("tradeshow");
  const [adding, setAdding] = useState(false);
  if (query.isLoading) return <Page><Skeleton className="h-96" /></Page>;
  if (query.error || !query.data) return <Page><ErrorState title="Events didn't load" /></Page>;
  const view = query.data;
  const add = async () => {
    try {
      await createCrmEvent({ name: name.trim(), type: type as "tradeshow" });
      setName("");
      setAdding(false);
      await queryClient.invalidateQueries({ queryKey: getListCrmEventsQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The event wasn't added.");
    }
  };
  return (
    <Page>
      <PageHeader
        icon={<IconMark><CalendarDays /></IconMark>}
        title="Events"
        description="Tradeshows, roundtables and webinars: where each stands, what it costs and what's still to do. Nothing here sends anything."
        actions={view.can_edit ? <Button size="sm" variant="primary" data-tour="events-add" onClick={() => setAdding(true)}><Plus /> Add event</Button> : undefined}
      />
      {adding ? (
        <Card className="mb-4 flex flex-wrap items-center gap-2 p-3">
          <Input aria-label="Event name" placeholder="Event name" value={name} onChange={(event) => setName(event.target.value)} className="max-w-xs" />
          <Select aria-label="Type" value={type} onChange={(event) => setType(event.target.value)} className="w-40">
            {Object.entries(TYPE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </Select>
          <Button size="sm" variant="primary" disabled={!name.trim()} onClick={add}>Add</Button>
          <Button size="sm" variant="ghost" onClick={() => setAdding(false)}>Cancel</Button>
        </Card>
      ) : null}
      {view.items.length === 0 ? (
        <EmptyState title="No events yet" description="Add the first event to start its checklist and approvals." />
      ) : (
        <div className="space-y-4" data-tour="events-list">
          {STAGES.map((stage) => {
            const rows = view.items.filter((item) => item.status === stage);
            if (!rows.length) return null;
            return (
              <Card key={stage}>
                <div className="border-b border-line-subtle px-4 py-2 text-sm font-medium text-fg">{stage} <span className="text-fg-muted">({rows.length})</span></div>
                <ul className="divide-y divide-line-subtle">
                  {rows.map((item) => (
                    <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2">
                      <div className="min-w-0">
                        <Link to={`/events/${item.id}`} className="font-medium text-fg hover:underline">{item.name}</Link>
                        <p className="text-xs text-fg-muted">{[item.city ?? item.location, item.date_start ? formatDay(item.date_start) : "No date yet", item.organiser].filter(Boolean).join(" · ")}</p>
                      </div>
                      <div className="flex items-center gap-2 text-xs text-fg-muted">
                        <Badge>{TYPE_LABELS[item.type ?? "tradeshow"]}</Badge>
                        {item.progress_total ? <span>{item.progress_done} of {item.progress_total} done</span> : null}
                        {item.expected_cost_cents != null ? <span>{money(item.expected_cost_cents, item.currency ?? "USD")}</span> : null}
                        {item.owner ? <span>{item.owner.name}</span> : null}
                      </div>
                    </li>
                  ))}
                </ul>
              </Card>
            );
          })}
        </div>
      )}
    </Page>
  );
}

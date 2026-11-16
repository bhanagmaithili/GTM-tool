import { useQueryClient } from "@tanstack/react-query";
import { CalendarDays } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { getEventDetailQueryKey, moveEventStatus, useEventDetail } from "@/shared/api/generated/events/events";
import type { EventDetail } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, CardHeader, ErrorState, IconMark, Page, PageHeader, Skeleton, toast } from "@/shared/ui";
import { EditDetailsDialog } from "./EditDetailsDialog";
import { ApprovalsPanel } from "./ApprovalsPanel";
import { ChecklistPanel } from "./ChecklistPanel";
import { ProgressPanel } from "./ProgressPanel";
import { DocumentsPanel } from "./DocumentsPanel";
import { money, TYPE_LABELS } from "./labels";
import { Stepper } from "./Stepper";
import { TAB_SLOTS } from "./tabSlots";

/** One event: its stage, what blocks the next one, approvals, documents and checklist, with tabs for the phases still to come. */
export default function EventDetailPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const query = useEventDetail(id);
  const [tab, setTab] = useState("overview");
  const [editing, setEditing] = useState(false);
  if (query.isLoading) return <Page><Skeleton className="h-96" /></Page>;
  if (query.error || !query.data) return <Page><ErrorState title="This event didn't load" /></Page>;
  const detail = query.data;
  const { event } = detail;
  const put = (next: EventDetail) => queryClient.setQueryData(getEventDetailQueryKey(id), next);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getEventDetailQueryKey(id) });
  const advance = async () => {
    if (!detail.next_status) return;
    try {
      put(await moveEventStatus(id, { to_status: detail.next_status as "Qualified" }));
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The event didn't move.");
    }
  };
  return (
    <Page>
      <PageHeader
        icon={<IconMark><CalendarDays /></IconMark>}
        eyebrow={<Link to="/events" className="hover:underline">Events</Link>}
        title={event.name}
        description={[TYPE_LABELS[event.type ?? "tradeshow"], event.city ?? event.location, event.organiser, event.date_start ? formatDay(event.date_start) : null, event.expected_cost_cents != null ? money(event.expected_cost_cents, event.currency ?? "USD") : null].filter(Boolean).join(" · ")}
        actions={
          <div className="flex gap-2">
            <Link to="/events/during"><Button size="sm" variant="secondary">Booth capture</Button></Link>
            {detail.can_edit ? <Button size="sm" variant="secondary" data-tour="event-edit-details" onClick={() => setEditing(true)}>Edit details</Button> : null}
            {detail.can_edit && detail.next_status ? <Button size="sm" variant="primary" onClick={advance}>Move to {detail.next_status}</Button> : null}
          </div>
        }
      />
      <div className="mb-4 space-y-2">
        <Stepper stages={detail.stages} current={event.status ?? "Proposed"} />
        {detail.next_status === "Confirmed" && detail.confirm_blockers?.length ? <p className="text-sm text-fg-muted">Confirmed needs {detail.confirm_blockers.join(" and ")}.</p> : null}
      </div>
      <div role="tablist" className="mb-4 flex gap-1 border-b border-line-subtle">
        {[{ key: "overview", label: "Overview", ready: true }, ...(detail.tabs ?? [])].map((item) => (
          <button key={item.key} role="tab" data-tour={`event-tab-${item.key}`} aria-selected={tab === item.key} type="button" onClick={() => setTab(item.key)} className={`px-3 py-1.5 text-sm ${tab === item.key ? "border-b-2 border-brand font-medium text-fg" : "text-fg-muted"}`}>
            {item.label} {item.ready ? null : <Badge>Soon</Badge>}
          </button>
        ))}
      </div>
      {tab === "overview" ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card data-tour="event-fit">
            <CardHeader title="Fit summary" />
            <CardBody className="text-sm text-fg-muted">{detail.fit_summary ? JSON.stringify(detail.fit_summary) : "The fit summary (how many of our accounts and the right people attend) will show here once it is built."}</CardBody>
          </Card>
          {detail.progress ? <ProgressPanel progress={detail.progress} /> : null}
          <ApprovalsPanel eventId={id} currency={event.currency ?? undefined} organiser={event.organiser} canEdit={detail.can_edit} approvals={detail.approvals ?? []} onChange={put} />
          <DocumentsPanel eventId={id} canEdit={detail.can_edit} documents={detail.documents ?? []} onChange={refresh} />
          <ChecklistPanel eventId={id} canEdit={detail.can_edit} items={detail.checklist ?? []} onChange={refresh} />
        </div>
      ) : (
        TAB_SLOTS[tab]?.render(id)
      )}
      {editing ? <EditDetailsDialog eventId={id} event={event} onClose={() => setEditing(false)} onSaved={refresh} /> : null}
    </Page>
  );
}

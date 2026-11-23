import { useQueryClient } from "@tanstack/react-query";
import { CalendarDays } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useLocation, useParams, useSearchParams } from "react-router-dom";

import { useGetEventFit } from "@/shared/api/generated/event-accounts/event-accounts";
import { getEventDetailQueryKey, moveEventStatus, useEventDetail, useGetEventFitResearch, useListEventSpendLines } from "@/shared/api/generated/events/events";
import { useBriefPackDrafts } from "@/shared/api/generated/events-during/events-during";
import type { EventDetail } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { useCan } from "@/shared/session/me";
import { Badge, Button, ErrorState, IconMark, Page, PageHeader, Skeleton, toast } from "@/shared/ui";
import { EventTasks } from "./EventTasks";
import { SpendLinesPanel } from "./SpendLinesPanel";
import { totalsText } from "./spendLines";
import { EditDetailsDialog } from "./EditDetailsDialog";
import { ApprovalsPanel } from "./ApprovalsPanel";
import { ChecklistPanel } from "./ChecklistPanel";
import { BriefPackSection } from "./BriefPackSection";
import { FitSection } from "./FitSection";
import { ProgressPanel, progressDone } from "./ProgressPanel";
import { ReadinessPanel, readinessCount } from "./ReadinessPanel";
import { plural, SectionStack, type StackSection } from "./SectionStack";
import { DocumentsPanel } from "./DocumentsPanel";
import { money, TYPE_LABELS } from "./labels";
import { humanise } from "./logistics/shared";
import { Stepper } from "./Stepper";
import { TAB_SLOTS } from "./tabSlots";

/** The panels draw their own card; inside a section the section is the card, so flatten it and keep only a header's buttons (the title is the section's). */
const FLATTEN = "min-w-0 [&>section]:rounded-none [&>section]:border-0 [&>section>div:first-child>h2]:sr-only [&>section>div:first-child:not(:has(button))]:hidden [&>section>div:first-child]:h-auto [&>section>div:first-child]:border-0 [&>section>div:first-child]:px-0 [&>section>div:first-child]:pb-2 [&>section>div:last-child]:px-0 [&>section>div:last-child]:py-0";

/** One event: its stage, what blocks the next one, approvals, documents and checklist, with tabs for the phases still to come. */
export default function EventDetailPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const query = useEventDetail(id);
  const spend = useListEventSpendLines(id).data;
  const [params, setParams] = useSearchParams();
  const { hash } = useLocation();
  const mayCapture = useCan("work_event_leads");
  const [editing, setEditing] = useState(false);
  const fit = useGetEventFit(id);
  const fitResearch = useGetEventFitResearch(id);
  const drafts = useBriefPackDrafts(id, { query: { enabled: mayCapture } });
  // The goodies inventory moved out of Logistics to the Events page, Setup tab: an old link to it (the Logistics anchor, or tab=inventory) lands there.
  if (hash === "#logistics-inventory" || params.get("tab") === "inventory") return <Navigate to="/events?tab=setup" replace />;
  if (query.isLoading) return <Page><Skeleton className="h-96" /></Page>;
  if (query.error || !query.data) return <Page><ErrorState title="This event didn't load" /></Page>;
  const detail = query.data;
  const { event } = detail;
  const tabs = [{ key: "overview", label: "Overview", ready: true }, ...(detail.tabs ?? [])];
  const asked = params.get("tab") ?? "overview";
  const tab = tabs.some((item) => item.key === asked) ? asked : "overview";
  const pickTab = (key: string) => setParams((prev) => { const next = new URLSearchParams(prev); if (key === "overview") next.delete("tab"); else next.set("tab", key); return next; }, { replace: true });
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
  const decided = (detail.approvals ?? []).filter((a) => !["waiting", "more_info"].includes(a.status)).length;
  const items = detail.checklist ?? [];
  const itemsDone = items.filter((i) => i.status === "done" || i.status === "not_needed").length;
  // Add a section here and it gets its jump link, header, count and fold control with no other change.
  const sections: StackSection[] = [
    { id: "fit", title: "Fit summary", tour: "event-fit", count: fitResearch.data?.running ? "Checking" : fitResearch.data?.exists ? ({ go: "Go", go_small: "Go small", skip: "Skip", not_enough_evidence: "Not enough evidence" } as Record<string, string>)[fitResearch.data.verdict ?? ""] ?? "Checked" : fit.data?.scored ? plural((fit.data.accounts ?? []).length, "account") + " rated (earlier score)" : "Not run yet", render: () => <FitSection eventId={id} /> },
    ...(detail.readiness ? [{ id: "readiness", title: "Readiness", tour: "event-readiness-section", count: readinessCount(detail.readiness), render: () => <ReadinessPanel readiness={detail.readiness!} /> }] : []),
    ...(detail.progress ? [{ id: "progress", title: "Progress", count: progressDone(detail.progress), render: () => <ProgressPanel progress={detail.progress!} stageLabels={detail.stage_labels} /> }] : []),
    { id: "approvals", title: "Approvals", count: plural((detail.approvals ?? []).length, "request"), done: (detail.approvals ?? []).length ? `${decided} of ${(detail.approvals ?? []).length} decided` : undefined, render: () => <div className={FLATTEN}><ApprovalsPanel eventId={id} currency={event.currency ?? undefined} organiser={event.organiser} canEdit={detail.can_edit} approvals={detail.approvals ?? []} onChange={put} /></div> },
    { id: "documents", title: "Documents", count: plural((detail.documents ?? []).length, "document"), render: () => <div className={FLATTEN}><DocumentsPanel eventId={id} canEdit={detail.can_edit} documents={detail.documents ?? []} onChange={refresh} /></div> },
    { id: "checklist", title: "Checklist", count: plural(items.length, "item"), done: items.length ? `${itemsDone} of ${items.length} done` : undefined, render: () => <div className={FLATTEN}><ChecklistPanel eventId={id} canEdit={detail.can_edit} items={items} onChange={refresh} stageLabels={detail.stage_labels} /></div> },
    { id: "spend", title: "Spend", tour: "event-spend", count: plural((spend?.lines ?? []).length, "line"), done: totalsText(spend?.totals) || undefined, render: () => (spend ? <SpendLinesPanel eventId={id} data={spend} /> : <Skeleton className="h-16" />) },
    ...(mayCapture ? [{ id: "brief", title: "Brief packs", tour: "event-brief-packs", count: drafts.data ? plural(drafts.data.length, "draft") : undefined, render: () => <BriefPackSection eventId={id} /> }] : []),
    { id: "tasks", title: "Tasks", tour: "event-tasks", render: () => <EventTasks eventId={id} name={event.name} canEdit={detail.can_edit} /> },
  ];
  return (
    <Page>
      <PageHeader
        icon={<IconMark><CalendarDays /></IconMark>}
        eyebrow={<Link to="/events" className="hover:underline">Events</Link>}
        title={<span className="whitespace-normal break-words">{event.name}</span>}
        description={[TYPE_LABELS[event.type ?? "tradeshow"] ?? humanise(event.type ?? ""), event.format, event.city ?? event.location, event.organiser, event.date_start ? formatDay(event.date_start) : null, event.expected_cost_cents != null ? money(event.expected_cost_cents, event.currency ?? "USD") : null].filter(Boolean).join(" · ")}
        actions={
          <div className="flex flex-wrap gap-2">
            {mayCapture ? <Button asChild size="sm" variant="secondary"><Link to="/events/during">Booth capture</Link></Button> : null}
            {detail.can_edit ? <Button size="sm" variant="secondary" data-tour="event-edit-details" onClick={() => setEditing(true)}>Edit details</Button> : null}
            {detail.can_edit && detail.next_status ? <Button size="sm" variant="primary" onClick={advance}>Move to {detail.next_status}</Button> : null}
          </div>
        }
      />
      <div className="flex min-w-0 flex-col gap-4 px-4 py-4 md:px-6">
        <div className="space-y-2">
          <Stepper stages={detail.stages} labels={detail.stage_labels} current={event.status ?? "Proposed"} />
          {detail.next_status === "Confirmed" && detail.confirm_blockers?.length ? <p role="status" className="rounded-md border border-warning/40 bg-warning-soft px-3 py-2 text-sm text-fg">Confirmed needs {detail.confirm_blockers.join(" and ")}.</p> : null}
        </div>
        <div role="tablist" className="flex flex-wrap gap-x-1 border-b border-line-subtle">
          {tabs.map((item) => (
            <button key={item.key} role="tab" data-tour={`event-tab-${item.key}`} aria-selected={tab === item.key} type="button" onClick={() => pickTab(item.key)} className={`whitespace-nowrap px-3 py-1.5 text-sm ${tab === item.key ? "border-b-2 border-brand font-medium text-fg" : "text-fg-muted"}`}>
              {item.label} {item.ready ? null : <Badge className="whitespace-nowrap">Soon</Badge>}
            </button>
          ))}
        </div>
        {tab === "overview" ? <SectionStack label="Overview sections" prefix="overview" store="events.overview.collapsed" tour="event-overview-jump" sections={sections} /> : <div className="min-w-0">{TAB_SLOTS[tab]?.render(id)}</div>}
      </div>
      {editing ? <EditDetailsDialog eventId={id} event={event} onClose={() => setEditing(false)} onSaved={refresh} /> : null}
    </Page>
  );
}

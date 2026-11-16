import { Link } from "react-router-dom";

import { formatDateTime, formatDay } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton } from "@/shared/ui";

import { humanise } from "../logistics/shared";
import { useCapturedLeads } from "./api";

const RATINGS = ["hot", "warm", "cold"] as const;
const OUTCOMES: Record<string, string> = { demo_scheduled: "Demo scheduled", cold: "Cold", no_show: "No show" };
const STATUSES: Record<string, string> = { pending: "Waiting for a decision", marketing_lead: "Marketing lead", rejected: "Rejected" };

/** The event page's Leads tab: who was captured at the booth, how hot, what happens next. Read-only; changes happen in the debrief. */
export function LeadsTab({ eventId }: { eventId: string }) {
  const query = useCapturedLeads(eventId);
  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.error) return <ErrorState title="Couldn't load the leads. Try again." action={<Button size="sm" variant="secondary" onClick={() => void query.refetch()}>Try again</Button>} />;
  const leads = query.data ?? [];
  if (!leads.length) {
    return <EmptyState title="No leads yet" description="Leads captured at the booth appear here." action={<Link to="/events/during"><Button size="sm" variant="secondary">Booth capture</Button></Link>} />;
  }
  return (
    <Card data-tour="event-leads-list">
      <CardHeader
        title={`Leads captured (${leads.length})`}
        actions={<Link to="/marketing-inbound" className="text-sm text-brand hover:underline">Open the lead inbox</Link>}
      />
      <CardBody>
        <p className="mb-3 flex flex-wrap gap-2 text-sm" aria-label="Leads by rating" data-tour="event-leads-ratings">
          {RATINGS.map((rating) => (
            <Badge key={rating}>{`${leads.filter((lead) => lead.rating === rating).length} ${rating}`}</Badge>
          ))}
          {leads.some((lead) => lead.rating && !RATINGS.includes(lead.rating as (typeof RATINGS)[number])) ? <Badge>{`${leads.filter((lead) => lead.rating && !RATINGS.includes(lead.rating as (typeof RATINGS)[number])).length} other`}</Badge> : null}
          {leads.some((lead) => !lead.rating) ? <Badge>{`${leads.filter((lead) => !lead.rating).length} unrated`}</Badge> : null}
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-fg-muted">
              <tr>
                <th className="py-1 pr-3 font-medium">Person</th>
                <th className="py-1 pr-3 font-medium">Company</th>
                <th className="py-1 pr-3 font-medium">Rating</th>
                <th className="py-1 pr-3 font-medium">Status</th>
                <th className="py-1 pr-3 font-medium">Next step</th>
                <th className="py-1 pr-3 font-medium">Captured</th>
              </tr>
            </thead>
            <tbody>
              {leads.map((lead) => (
                <tr key={lead.lead_id} className="border-t border-line-subtle align-top">
                  <td className="py-2 pr-3">
                    <Link to="/marketing-inbound" className="font-medium text-fg hover:underline">{lead.name}</Link>
                    {lead.title ? <p className="text-xs text-fg-muted">{lead.title}</p> : null}
                  </td>
                  <td className="py-2 pr-3">{lead.company ?? "Not given"}</td>
                  <td className="py-2 pr-3">{lead.rating ? humanise(lead.rating) : "Not rated"}</td>
                  <td className="py-2 pr-3">
                    {STATUSES[lead.status] ?? humanise(lead.status)}
                    {lead.outcome ? <p className="text-xs text-fg-muted">{OUTCOMES[lead.outcome] ?? humanise(lead.outcome)}</p> : null}
                  </td>
                  <td className="py-2 pr-3">
                    {lead.next_step ?? "None yet"}
                    {lead.next_step_due ? <p className="text-xs text-fg-muted">Due {formatDay(lead.next_step_due)}</p> : null}
                  </td>
                  <td className="py-2 pr-3 text-xs text-fg-muted">
                    {lead.captured_by ?? "Unknown"}
                    {lead.captured_at ? <p>{formatDateTime(lead.captured_at)}</p> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardBody>
    </Card>
  );
}

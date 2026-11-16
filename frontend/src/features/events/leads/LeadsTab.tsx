import { Link } from "react-router-dom";

import { formatDateTime, formatDay } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton } from "@/shared/ui";

import { humanise } from "../logistics/shared";
import { useCapturedLeads } from "./api";

const RATINGS = ["hot", "warm", "cold"] as const;
const OUTCOMES: Record<string, string> = { demo_scheduled: "Demo scheduled", cold: "Cold", no_show: "No show" };
const RATING_TONE: Record<string, "danger" | "warning" | "info"> = { hot: "danger", warm: "warning", cold: "info" };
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
        actions={<Link to="/marketing-inbound" className="text-sm text-accent underline-offset-2 hover:underline">Open the lead inbox</Link>}
      />
      <CardBody className="min-w-0">
        <p className="mb-3 flex flex-wrap gap-2 text-sm" aria-label="Leads by rating" data-tour="event-leads-ratings">
          {RATINGS.map((rating) => (
            <Badge key={rating} tone={RATING_TONE[rating]}>{`${leads.filter((lead) => lead.rating === rating).length} ${rating}`}</Badge>
          ))}
          {leads.some((lead) => lead.rating && !RATINGS.includes(lead.rating as (typeof RATINGS)[number])) ? <Badge>{`${leads.filter((lead) => lead.rating && !RATINGS.includes(lead.rating as (typeof RATINGS)[number])).length} other`}</Badge> : null}
          {leads.some((lead) => !lead.rating) ? <Badge>{`${leads.filter((lead) => !lead.rating).length} unrated`}</Badge> : null}
        </p>
        {/* One markup, two layouts: below md every lead is a stacked card with labelled fields; from md up it is a table. */}
        <table className="block w-full min-w-0 text-left text-sm md:table">
          <thead className="hidden text-xs text-fg-muted md:table-header-group">
            <tr>
              <th className="py-1 pr-3 font-medium">Person</th>
              <th className="py-1 pr-3 font-medium">Company</th>
              <th className="py-1 pr-3 font-medium">Rating</th>
              <th className="py-1 pr-3 font-medium">Status</th>
              <th className="py-1 pr-3 font-medium">Next step</th>
              <th className="py-1 pr-3 font-medium">Captured</th>
            </tr>
          </thead>
          <tbody className="flex flex-col gap-3 md:table-row-group">
            {leads.map((lead) => (
              <tr key={lead.lead_id} className="flex min-w-0 flex-col gap-3 rounded-lg border border-line-subtle p-3 align-top md:table-row md:rounded-none md:border-0 md:border-t md:p-0">
                <td className="block min-w-0 break-words md:table-cell md:py-2 md:pr-3">
                  <Link to="/marketing-inbound" className="font-medium text-fg hover:underline">{lead.name}</Link>
                  {lead.title ? <p className="break-words text-xs text-fg-muted">{lead.title}</p> : null}
                </td>
                <td className="block min-w-0 break-words md:table-cell md:py-2 md:pr-3">
                  <Label>Company</Label>
                  {lead.company ?? "Not given"}
                </td>
                <td className="block md:table-cell md:py-2 md:pr-3">
                  <Label>Rating</Label>
                  <RatingBadge rating={lead.rating} />
                </td>
                <td className="block min-w-0 break-words md:table-cell md:py-2 md:pr-3">
                  <Label>Status</Label>
                  {STATUSES[lead.status] ?? humanise(lead.status)}
                  {lead.outcome ? <p className="text-xs text-fg-muted">{OUTCOMES[lead.outcome] ?? humanise(lead.outcome)}</p> : null}
                </td>
                <td className="block min-w-0 whitespace-pre-line break-words md:table-cell md:py-2 md:pr-3">
                  <Label>Next step</Label>
                  {lead.next_step ?? "None yet"}
                  {lead.next_step_due ? <p className="text-xs text-fg-muted">Due {formatDay(lead.next_step_due)}</p> : null}
                </td>
                <td className="block min-w-0 break-words text-xs text-fg-muted md:table-cell md:py-2 md:pr-3">
                  <Label>Captured</Label>
                  {lead.captured_by ? <span>{lead.captured_by}</span> : null}
                  {lead.captured_at ? <p>{formatDateTime(lead.captured_at)}</p> : null}
                  {!lead.captured_by && !lead.captured_at ? <span>Not recorded</span> : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardBody>
    </Card>
  );
}

/** A field name shown only on the stacked (narrow) layout; the table has its own header row. */
function Label({ children }: { children: string }) {
  return <span className="mb-0.5 block text-xs font-medium text-fg-muted md:hidden">{children}</span>;
}

/** The rating in words and colour, never colour alone. */
function RatingBadge({ rating }: { rating?: string | null }) {
  if (!rating) return <Badge>Not rated</Badge>;
  return <Badge tone={RATING_TONE[rating] ?? "neutral"}>{humanise(rating)}</Badge>;
}

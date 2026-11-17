import { useState } from "react";
import { Link } from "react-router-dom";

import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatDay } from "@/shared/lib/format";
import { useCan } from "@/shared/session/me";
import { Badge, Button, Card, CardBody, CardHeader, EmptyState, ErrorState, Segmented, Select, Skeleton, toast } from "@/shared/ui";

import type { EventLead } from "../during/api";
import { humanise } from "../logistics/shared";
import { ScanImport } from "./ScanImport";
import { FollowupCard } from "./FollowupCard";
import { useCapturedLeads, useConvertLead, useEndStatuses, useSetEndStatus } from "./api";

const CONVERTED = "converted to deal";
type Show = "open" | "ended" | "all";

const RATINGS = ["hot", "warm", "cold"] as const;
const OUTCOMES: Record<string, string> = { demo_scheduled: "Demo scheduled", cold: "Cold", no_show: "No show" };
const RATING_TONE: Record<string, "danger" | "warning" | "info"> = { hot: "danger", warm: "warning", cold: "info" };
const STATUSES: Record<string, string> = { pending: "Waiting for a decision", marketing_lead: "Marketing lead", rejected: "Rejected" };

/**
 * The event page's Leads tab: who was captured at the booth, how hot, what happens next, and how each lead ended. People who work event leads end a lead
 * (converted to deal, not interested, no response, closed) or convert it to a deal here; an ended lead leaves the Open list and stays under Ended. Rating, next step and
 * outcome are still changed in the debrief.
 */
export function LeadsTab({ eventId }: { eventId: string }) {
  const query = useCapturedLeads(eventId);
  const mayWork = useCan("work_event_leads");
  const words = useEndStatuses(mayWork);
  const setEnd = useSetEndStatus(eventId);
  const convert = useConvertLead(eventId);
  const [show, setShow] = useState<Show>("open");
  const [importing, setImporting] = useState(false);
  const importUi = mayWork ? (importing ? <ScanImport eventId={eventId} onClose={() => setImporting(false)} /> : <div><Button size="sm" variant="secondary" onClick={() => setImporting(true)}>Import scan file</Button></div>) : null;
  const fail = (problem: unknown) => toast.error(isApiError(problem) ? problem.message : "That didn't save.");
  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.error) return <ErrorState title="Couldn't load the leads. Try again." action={<Button size="sm" variant="secondary" onClick={() => void query.refetch()}>Try again</Button>} />;
  const everyLead = query.data ?? [];
  const endedCount = everyLead.filter((lead) => lead.end_status).length;
  const leads = everyLead.filter((lead) => (show === "all" ? true : show === "ended" ? Boolean(lead.end_status) : !lead.end_status));
  if (!everyLead.length) {
    return <div className="flex min-w-0 flex-col gap-3">{importUi}<EmptyState title="No leads yet" description="Leads captured at the booth appear here." action={<Link to="/events/during"><Button size="sm" variant="secondary">Booth capture</Button></Link>} /></div>;
  }
  return (
    <div className="flex min-w-0 flex-col gap-3">
    <FollowupCard eventId={eventId} />
      {importUi}
    <Card data-tour="event-leads-list">
      <CardHeader
        title={`Leads captured (${everyLead.length})`}
        actions={<Link to="/marketing-inbound" className="text-sm text-accent underline-offset-2 hover:underline">Open the lead inbox</Link>}
      />
      <CardBody className="min-w-0">
        <div className="mb-3" data-tour="event-leads-filter">
          <Segmented<Show>
            label="Which leads to show"
            value={show}
            onChange={setShow}
            options={[
              { value: "open", label: `Open (${everyLead.length - endedCount})` },
              { value: "ended", label: `Ended (${endedCount})` },
              { value: "all", label: `All (${everyLead.length})` },
            ]}
          />
        </div>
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
              <th className="py-1 pr-3 font-medium">Ending</th>
            </tr>
          </thead>
          <tbody className="flex flex-col gap-3 md:table-row-group">
            {!leads.length ? (
              <tr className="block md:table-row">
                <td colSpan={7} className="block py-6 text-center text-sm text-fg-muted md:table-cell" data-tour="event-leads-none">
                  {show === "ended" ? "No ended leads yet." : "No open leads: every lead has ended. Choose Ended or All to see them."}
                </td>
              </tr>
            ) : null}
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
                <td className="block min-w-0 break-words md:table-cell md:py-2 md:pr-3" data-tour="event-lead-ending">
                  <Label>Ending</Label>
                  <Ending
                    lead={lead}
                    statuses={words.data?.statuses ?? []}
                    editable={mayWork}
                    busy={setEnd.isPending || convert.isPending}
                    onEnd={(endStatus) => setEnd.mutate({ leadId: lead.lead_id, endStatus }, { onError: fail })}
                    onConvert={() =>
                      convert.mutate(lead.lead_id, {
                        onError: fail,
                        onSuccess: (done) => toast.success(done.created ? `Deal made: ${done.deal_name}` : `Linked to the open deal: ${done.deal_name}`),
                      })
                    }
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardBody>
    </Card>
    </div>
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

/** How the lead ended: a dropdown that always shows the chosen value, Convert to deal (or the plain reason it can't), and the deal once there is one. */
function Ending({ lead, statuses, editable, busy, onEnd, onConvert }: { lead: EventLead; statuses: string[]; editable: boolean; busy: boolean; onEnd: (value: string | null) => void; onConvert: () => void }) {
  const current = lead.end_status ?? "";
  const converted = current === CONVERTED && Boolean(lead.deal_id);
  const dealLink = lead.deal_id ? (
    <Link to={`/deals/${lead.deal_id}`} className="text-xs text-accent underline-offset-2 hover:underline">Open the deal</Link>
  ) : null;
  if (!editable) {
    return (
      <div className="flex min-w-0 flex-col gap-1">
        {current ? <Badge tone={converted ? "success" : "neutral"}>{humanise(current)}</Badge> : <span className="text-fg-muted">Open</span>}
        {dealLink}
      </div>
    );
  }
  const options = statuses.filter((word) => word !== CONVERTED);
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      {converted ? (
        <Badge tone="success">{humanise(current)}</Badge>
      ) : (
        <Select aria-label={`How ${lead.name} ended`} value={current} disabled={busy} onChange={(event) => onEnd(event.target.value || null)} className="w-full">
          <option value="">Open</option>
          {options.map((word) => <option key={word} value={word}>{humanise(word)}</option>)}
          {current && !options.includes(current) ? <option value={current} disabled>{humanise(current)}</option> : null}
        </Select>
      )}
      {converted ? (
        dealLink
      ) : (
        <>
          <Button size="xs" variant="secondary" disabled={busy || Boolean(lead.convert_blocked)} onClick={onConvert}>Convert to deal</Button>
          {lead.convert_blocked ? <p className="text-xs text-fg-muted">{lead.convert_blocked}</p> : null}
        </>
      )}
    </div>
  );
}

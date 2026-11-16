import { isApiError } from "@/shared/api/http";
import { useState } from "react";

import { Badge, Button, EmptyState, ErrorState, Input, Select, Spinner, Textarea, toast } from "@/shared/ui";

import { humanise } from "../logistics/shared";
import { StatusOptions } from "../logistics/Section";

import { SlotButton } from "../SlotRun";
import { useDebrief, useDecideSuggestion, useEditLead, useLogTouch, useRunDebrief, type EventLead, type LeadEdit, type Outcome, type Rating } from "./api";

/** Every value the backend can store for a lead's outcome ("" is no outcome yet). A stored value outside these is still shown, humanised. */
const OUTCOMES: Record<string, string> = { "": "Open", demo_scheduled: "Demo scheduled", cold: "Cold", no_show: "No-show" };
/** Every value the backend can store for a rating. */
const RATINGS: Record<string, string> = { hot: "Hot", warm: "Warm", cold: "Cold" };
const LEAD_STATUS: Record<string, string> = { pending: "Waiting for a decision", marketing_lead: "Marketing lead", rejected: "Rejected" };

/** Ask the debrief agent about the day's leads. Its proposals show on each lead below, and nothing changes until a person applies one. */
function AskDebrief({ eventId, refresh }: { eventId: string; refresh: () => unknown }) {
  const run = useRunDebrief(eventId);
  const [day, setDay] = useState("");
  const [transcript, setTranscript] = useState("");
  return (
    <div className="flex min-w-0 flex-col gap-2 rounded-lg border border-line bg-surface-raised p-3" data-tour="event-debrief-run">
      <p className="text-fg-muted">Paste the day's notes or a call transcript and ask the agent to propose a rating, status and next step for each lead. It only proposes: you apply or dismiss each one.</p>
      <div className="flex min-w-0 flex-col gap-2 sm:flex-row sm:items-center">
        <label htmlFor="debrief-day" className="text-sm text-fg-muted">Day (optional)</label>
        <Input id="debrief-day" type="date" className="w-full sm:w-44" value={day} onChange={(event) => setDay(event.target.value)} />
      </div>
      <Textarea aria-label="Transcript or notes for the debrief" rows={4} maxLength={20000} className="w-full" placeholder="Transcript or notes (optional)" value={transcript} onChange={(event) => setTranscript(event.target.value)} />
      <SlotButton slot="events.debrief" run={() => run.mutateAsync({ day: day || null, transcript: transcript.trim() || null })} refresh={refresh} note="Asked. Proposals show on the leads below when ready.">Run debrief</SlotButton>
    </div>
  );
}

/** The day's event leads in one place: set rating, status, next step and due date for each. Every change is written to the lead's history. */
export function DebriefPanel({ eventId }: { eventId: string }) {
  const debrief = useDebrief(eventId);
  const edit = useEditLead(eventId);
  const decide = useDecideSuggestion(eventId);
  const touch = useLogTouch(eventId);
  const fail = (problem: unknown) => toast.error(isApiError(problem) ? problem.message : "That didn't save.");
  const change = (lead: EventLead, changes: LeadEdit) => edit.mutate({ leadId: lead.lead_id, edit: changes }, { onError: fail });

  if (debrief.isLoading) return <Spinner />;
  if (debrief.isError) return <ErrorState title="Couldn't load the debrief. Try again." action={<Button size="sm" variant="secondary" onClick={() => void debrief.refetch()}>Try again</Button>} />;
  const leads = debrief.data?.leads ?? [];
  if (!leads.length) return <EmptyState title="No leads from this event yet" description="Leads captured on a phone at the booth show here." />;
  const counts = debrief.data?.counts ?? {};
  return (
    <div className="flex flex-col gap-3" data-tour="event-debrief">
      <AskDebrief eventId={eventId} refresh={() => debrief.refetch()} />
      <p className="text-fg-muted">
        {counts.total} leads: {counts.hot ?? 0} hot, {counts.warm ?? 0} warm, {counts.cold ?? 0} cold. {counts.untouched ?? 0} still have no next step.
      </p>
      <ul className="flex flex-col gap-3">
        {leads.map((lead) => (
          <li key={lead.lead_id} className="flex flex-col gap-2 rounded-lg border border-line bg-surface-raised p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <span className="font-medium">{lead.name}</span>
                <span className="text-fg-muted">
                  {lead.title ? ` · ${lead.title}` : ""}
                  {lead.company ? ` · ${lead.company}` : ""}
                </span>
              </div>
              <div className="flex items-center gap-1.5">
                {lead.account ? <Badge tone="info">{lead.account.name}</Badge> : <Badge>No account yet</Badge>}
                {lead.account?.open_deal_stage ? <Badge tone="warning">Open deal</Badge> : null}
                <Badge tone={lead.status === "marketing_lead" ? "success" : "neutral"}>{lead.status === "marketing_lead" ? `With ${lead.assigned_to ?? "owner"}` : (LEAD_STATUS[lead.status] ?? humanise(lead.status))}</Badge>
              </div>
            </div>
            {lead.note ? <p className="text-fg-muted">{lead.note}</p> : null}
            {lead.suggestion ? (
              <div className="flex flex-wrap items-center gap-2 rounded-md bg-surface-overlay px-2 py-1.5">
                <span>
                  Agent proposes: {[lead.suggestion.rating && humanise(lead.suggestion.rating), lead.suggestion.status && humanise(lead.suggestion.status), lead.suggestion.next_step, lead.suggestion.persona_to_pursue && `pursue ${lead.suggestion.persona_to_pursue}`].filter(Boolean).join(" · ")}
                </span>
                <Button size="xs" variant="primary" onClick={() => decide.mutate({ id: lead.suggestion_id!, verb: "apply" }, { onError: fail })}>
                  Apply
                </Button>
                <Button size="xs" variant="ghost" onClick={() => decide.mutate({ id: lead.suggestion_id!, verb: "dismiss" }, { onError: fail })}>
                  Dismiss
                </Button>
              </div>
            ) : null}
            <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
              <Select aria-label={`Rating for ${lead.name}`} value={lead.rating ?? ""} onChange={(event) => change(lead, { rating: event.target.value as Rating })}>
                {lead.rating ? null : (
                  <option value="" disabled>
                    Not rated
                  </option>
                )}
                <StatusOptions value={lead.rating} map={RATINGS} />
              </Select>
              <Select aria-label={`Outcome for ${lead.name}`} value={lead.outcome ?? ""} onChange={(event) => change(lead, { outcome: (event.target.value || null) as Outcome | null })}>
                <StatusOptions value={lead.outcome ?? ""} map={OUTCOMES} />
              </Select>
              <Input
                aria-label={`Next step for ${lead.name}`}
                className="col-span-2 md:col-span-1"
                defaultValue={lead.next_step ?? ""}
                placeholder="Next step"
                onBlur={(event) => event.target.value.trim() !== (lead.next_step ?? "") && change(lead, { next_step: event.target.value.trim() || null })}
              />
              <Input aria-label={`Due date for ${lead.name}`} type="date" defaultValue={lead.next_step_due ?? ""} onBlur={(event) => event.target.value !== (lead.next_step_due ?? "") && change(lead, { next_step_due: event.target.value || null })} />
            </div>
            <div className="flex flex-wrap gap-2">
              {lead.status === "pending" ? (
                <Button size="sm" disabled={edit.isPending} onClick={() => change(lead, { status: "marketing_lead" })}>
                  Accept as marketing lead
                </Button>
              ) : null}
              {(["dinner", "lunch", "coffee"] as const).map((kind) => (
                <Button key={kind} size="sm" variant="ghost" onClick={() => touch.mutate({ leadId: lead.lead_id, kind }, { onSuccess: () => toast.success(`Logged a ${kind} invite`), onError: fail })}>
                  Invited to {kind}
                </Button>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

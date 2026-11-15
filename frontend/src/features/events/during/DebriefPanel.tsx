import { toast } from "sonner";

import { isApiError } from "@/shared/api/http";
import { Badge, Button, EmptyState, Input, Select, Spinner } from "@/shared/ui";

import { useDebrief, useDecideSuggestion, useEditLead, useLogTouch, type EventLead, type LeadEdit, type Outcome, type Rating } from "./api";

const OUTCOMES: { value: Outcome | ""; label: string }[] = [
  { value: "", label: "Open" },
  { value: "demo_scheduled", label: "Demo scheduled" },
  { value: "cold", label: "Cold" },
  { value: "no_show", label: "No-show" },
];

/** The day's event leads in one place: set rating, status, next step and due date for each. Every change is written to the lead's history. */
export function DebriefPanel({ eventId }: { eventId: string }) {
  const debrief = useDebrief(eventId);
  const edit = useEditLead(eventId);
  const decide = useDecideSuggestion(eventId);
  const touch = useLogTouch(eventId);
  const fail = (problem: unknown) => toast.error(isApiError(problem) ? problem.message : "That didn't save.");
  const change = (lead: EventLead, changes: LeadEdit) => edit.mutate({ leadId: lead.lead_id, edit: changes }, { onError: fail });

  if (debrief.isLoading) return <Spinner />;
  const leads = debrief.data?.leads ?? [];
  if (!leads.length) return <EmptyState title="No leads from this event yet" description="Leads captured on a phone at the booth show here." />;
  const counts = debrief.data?.counts ?? {};
  return (
    <div className="flex flex-col gap-3" data-tour="event-debrief">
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
                <Badge tone={lead.status === "marketing_lead" ? "success" : "neutral"}>{lead.status === "marketing_lead" ? `With ${lead.assigned_to ?? "owner"}` : lead.status.replace("_", " ")}</Badge>
              </div>
            </div>
            {lead.note ? <p className="text-fg-muted">{lead.note}</p> : null}
            {lead.suggestion ? (
              <div className="flex flex-wrap items-center gap-2 rounded-md bg-surface-overlay px-2 py-1.5">
                <span>
                  Agent proposes: {[lead.suggestion.rating, lead.suggestion.status?.replace("_", " "), lead.suggestion.next_step, lead.suggestion.persona_to_pursue && `pursue ${lead.suggestion.persona_to_pursue}`].filter(Boolean).join(" · ")}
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
                <option value="" disabled>
                  Rating
                </option>
                <option value="hot">Hot</option>
                <option value="warm">Warm</option>
                <option value="cold">Cold</option>
              </Select>
              <Select aria-label={`Status for ${lead.name}`} value={lead.outcome ?? ""} onChange={(event) => change(lead, { outcome: (event.target.value || null) as Outcome | null })}>
                {OUTCOMES.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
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
                <Button size="sm" onClick={() => change(lead, { status: "marketing_lead" })}>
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

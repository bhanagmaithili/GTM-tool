import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { FinanceApproval } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, Field, Input } from "@/shared/ui";
import { amountText, useNeedsReason, when } from "./approvalParts";
import { APPROVAL_LABELS, decisionLabel, decisionsFor, needsReason, STATUS_TONES } from "./labels";

interface Props {
  approval: FinanceApproval;
  /** Whether to link to the event page: Finance accounts can't open it, so it is plain text for them. */
  linkEvent: boolean;
  onDecide: (approval: FinanceApproval, decision: string, reason: string | null) => Promise<void>;
  onComment: (approval: FinanceApproval, text: string) => Promise<void>;
}

/** One request as a compact card: what kind, which event, the amount, its state, who asked and when, the vendor and who is still needed. The answers an approver may give stay on the card; a comment sits behind one click. */
export function ApprovalRequestCard({ approval, linkEvent, onDecide, onComment }: Props) {
  const [reason, setReason] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const why = useNeedsReason(approval.id, reason);
  const say = useNeedsReason(`${approval.id}-comment`, comment);
  const { event } = approval;
  const where = [event.city ?? event.location, event.date_start ? `${formatDay(event.date_start)}${event.date_end && event.date_end !== event.date_start ? ` to ${formatDay(event.date_end)}` : ""}` : null, event.organiser].filter(Boolean).join(" · ");
  const run = async (work: () => Promise<void>, done?: () => void) => {
    setBusy(true);
    try {
      await work();
      done?.();
    } finally {
      setBusy(false);
    }
  };
  const needed = approval.status === "waiting" && approval.still_needed?.length ? approval.still_needed.map((person) => person.name).join(", ") : null;
  const reasonNeeded = decisionsFor(approval.kind).some((decision) => needsReason(approval.kind, decision));
  return (
    <Card data-tour="approval-request" className="min-w-0">
      <CardBody className="min-w-0 space-y-2 text-sm">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <Badge tone="neutral">{APPROVAL_LABELS[approval.kind] ?? approval.kind}</Badge>
          <Badge tone={STATUS_TONES[approval.status] ?? "neutral"}>{approval.status.replace("_", " ")}</Badge>
          <span className={approval.amount_cents != null ? "ml-auto text-base font-semibold" : "ml-auto text-fg-muted"}>{amountText(approval.amount_cents, approval.currency)}</span>
        </div>
        <h2 className="text-base font-medium break-words text-fg">
          {linkEvent ? <Link to={`/events/${event.id}`} className="hover:underline">{event.name}</Link> : event.name}
        </h2>
        {where ? <p className="text-xs break-words text-fg-muted">{where}</p> : null}
        {approval.purpose ? <p className="break-words"><span className="text-fg-muted">For: </span>{approval.purpose}</p> : null}
        {approval.vendor ? <p className="break-words"><span className="text-fg-muted">Vendor: </span>{approval.vendor}</p> : null}
        {approval.note ? <p className="whitespace-pre-line break-words text-fg-muted">{approval.note}</p> : null}
        <p className="text-xs break-words text-fg-muted">Asked by {approval.requested_by?.name ?? "someone"}, {when(approval.created_at)}</p>
        {needed ? <p className="text-xs font-medium break-words">Still needed: {needed}</p> : null}
        {approval.documents?.length ? (
          <ul className="flex min-w-0 flex-col gap-1 text-xs" aria-label="Event files">
            {approval.documents.map((file) => (
              <li key={file.id} className="min-w-0 break-all">{file.url ? <a href={file.url} target="_blank" rel="noreferrer" className="inline-flex items-start gap-1 text-accent hover:underline">{file.filename}<ExternalLink className="mt-0.5 size-3 shrink-0" /></a> : file.filename}</li>
            ))}
          </ul>
        ) : null}
        {approval.decisions?.length ? (
          <ul className="space-y-0.5" aria-label="Answers so far">
            {approval.decisions.map((decision, index) => (
              <li key={index} className="text-xs break-words text-fg-muted">
                {decision.decided_by?.name ?? "Someone"}: {decisionLabel(approval.kind, decision.decision)}
                {decision.reason ? `. ${decision.reason}` : ""} <span className="text-fg-subtle">({when(decision.decided_at)})</span>
              </li>
            ))}
          </ul>
        ) : null}
        {approval.can_decide ? (
          <div className="space-y-2 border-t border-line-subtle pt-2">
            <Field label="Reason" hint={approval.kind === "qualification" ? "Needed for every answer on a qualification: Go, Go small, Skip or more information. Only the CEO answers it; everyone else can comment." : reasonNeeded ? "Optional when you approve or say Go. Needed to reject, ask for more information or go with changes." : undefined}>
              <Input ref={why.box as never} placeholder="Why, in a few words" value={reason} onChange={(event) => { setReason(event.target.value); why.clear(); }} />
            </Field>
            <div className="flex flex-wrap items-start gap-2">
              {decisionsFor(approval.kind).map((decision) => {
                const required = needsReason(approval.kind, decision);
                const send = () => run(() => onDecide(approval, decision, reason.trim() || null), () => setReason(""));
                return (
                  <div key={decision} className="flex flex-col gap-1">
                    <Button size="sm" variant={decision === "approve" || decision === "go" ? "primary" : decision === "reject" || decision === "no_go" ? "danger" : "secondary"} disabled={busy} className="h-auto min-h-7 whitespace-normal py-1" {...why.aria(decision, required)} onClick={required ? why.guard(decision, send) : send}>
                      {decisionLabel(approval.kind, decision)}
                    </Button>
                    {why.hint(decision)}
                  </div>
                );
              })}
            </div>
          </div>
        ) : null}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line-subtle pt-2">
          <Link to={`/approvals/${approval.id}`} className="text-sm font-medium text-accent hover:underline">Open the request</Link>
        </div>
        <details className="group">
          <summary className="cursor-pointer text-xs text-accent hover:underline">Comment on this request</summary>
          <div className="mt-2 space-y-2">
            <Field label="Comment" hint="A comment is not a yes or a no.">
              <Input ref={say.box as never} placeholder="Write a comment" value={comment} onChange={(event) => { setComment(event.target.value); say.clear(); }} />
            </Field>
            <div className="flex flex-col gap-1">
              <Button size="sm" variant="secondary" disabled={busy} {...say.aria("comment", true)} onClick={say.guard("comment", () => run(() => onComment(approval, comment.trim()), () => setComment("")))}>Comment</Button>
              {say.hint("comment")}
            </div>
          </div>
        </details>
      </CardBody>
    </Card>
  );
}

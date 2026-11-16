import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { FinanceApproval } from "@/shared/api/generated/model";
import { formatDateTime, formatDay } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, Input } from "@/shared/ui";
import { APPROVAL_LABELS, DECISION_LABELS, decisionsFor, money, NEEDS_REASON, STATUS_TONES } from "./labels";

interface Props {
  approval: FinanceApproval;
  /** Whether to link to the event page: Finance accounts can't open it, so it is plain text for them. */
  linkEvent: boolean;
  onDecide: (approval: FinanceApproval, decision: string, reason: string | null) => Promise<void>;
  onComment: (approval: FinanceApproval, text: string) => Promise<void>;
}

/** One request, with what it is for and who has answered, the answers an approver may give, and a comment box for anyone who can see it. */
export function ApprovalRequestCard({ approval, linkEvent, onDecide, onComment }: Props) {
  const [reason, setReason] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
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
  return (
    <Card data-tour="approval-request">
      <CardBody className="space-y-2 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          {linkEvent ? <Link to={`/events/${event.id}`} className="font-medium text-fg hover:underline">{event.name}</Link> : <span className="font-medium text-fg">{event.name}</span>}
          <Badge tone={STATUS_TONES[approval.status] ?? "neutral"}>{approval.status.replace("_", " ")}</Badge>
          <Link to={`/approvals/${approval.id}`} className="text-xs text-accent hover:underline">Open the request</Link>
          <span className="text-fg-muted">{APPROVAL_LABELS[approval.kind] ?? approval.kind}</span>
          {approval.amount_cents != null ? <span className="font-medium">{money(approval.amount_cents, approval.currency)}</span> : <span className="text-fg-muted">{approval.currency}</span>}
        </div>
        {where ? <p className="text-xs text-fg-muted">{where}</p> : null}
        {approval.purpose ? <p><span className="text-fg-muted">For: </span>{approval.purpose}</p> : null}
        {approval.vendor ? <p><span className="text-fg-muted">Vendor: </span>{approval.vendor}</p> : null}
        {approval.note ? <p className="whitespace-pre-line text-fg-muted">{approval.note}</p> : null}
        <p className="text-xs text-fg-muted">Asked by {approval.requested_by?.name ?? "someone"} on {formatDateTime(approval.created_at)}</p>
        {approval.documents?.length ? (
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs" aria-label="Event files">
            {approval.documents.map((file) => (
              <li key={file.id}>{file.url ? <a href={file.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">{file.filename}<ExternalLink className="size-3" /></a> : file.filename}</li>
            ))}
          </ul>
        ) : null}
        {approval.decisions?.map((decision, index) => (
          <p key={index} className="text-xs text-fg-muted">
            {decision.decided_by?.name ?? "Someone"}: {DECISION_LABELS[decision.decision] ?? decision.decision}
            {decision.reason ? `. ${decision.reason}` : ""} <span className="text-fg-subtle">({formatDateTime(decision.decided_at)})</span>
          </p>
        ))}
        {approval.status === "waiting" && approval.still_needed?.length ? <p className="text-xs text-fg-muted">Still needed: {approval.still_needed.map((person) => person.name).join(", ")}</p> : null}
        {approval.can_decide ? (
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Input aria-label="Reason" placeholder="Reason (needed to reject, ask or change)" value={reason} onChange={(event) => setReason(event.target.value)} className="max-w-xs" />
            {decisionsFor(approval.kind).map((decision) => (
              <Button key={decision} size="sm" variant={decision === "approve" || decision === "go" ? "primary" : "ghost"} disabled={busy || (NEEDS_REASON.has(decision) && !reason.trim())} onClick={() => run(() => onDecide(approval, decision, reason.trim() || null), () => setReason(""))}>
                {DECISION_LABELS[decision]}
              </Button>
            ))}
          </div>
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          <Input aria-label="Comment" placeholder="Write a comment" value={comment} onChange={(event) => setComment(event.target.value)} className="max-w-md" />
          <Button size="sm" variant="ghost" disabled={busy || !comment.trim()} onClick={() => run(() => onComment(approval, comment.trim()), () => setComment(""))}>Comment</Button>
        </div>
      </CardBody>
    </Card>
  );
}

import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";

import { addApprovalNote, correctApprovalRequest, decideFromTheApprovalsPage, getApprovalRequestDetailQueryKey, linkApprovalDocument, useApprovalRequestDetail } from "@/shared/api/generated/events/events";
import type { ApprovalRequest, HistoryItem } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatDay } from "@/shared/lib/format";
import { meCan } from "@/shared/session/can";
import { useAuth } from "@/shared/session/auth";
import { useMe } from "@/shared/session/me";
import { APPROVALS_CAPABILITIES, isFinanceRole } from "@/shared/session/roles";
import { Badge, Button, Card, CardBody, CardHeader, ErrorState, Input, Page, PageHeader, Select, Skeleton, Textarea, toast } from "@/shared/ui";
import { APPROVAL_LABELS, DECISION_LABELS, decisionsFor, DOC_KIND_LABELS, money, NEEDS_REASON, STATUS_TONES } from "./labels";

const KIND_WORDS: Record<string, string> = { ask: "Asked", note: "Note", comment: "Comment", document: "Linked a document", change: "Changed", email: "Email queued" };

function historyWords(item: HistoryItem): string {
  if (item.kind === "decision") return `${DECISION_LABELS[item.decision ?? ""] ?? item.decision ?? "Answered"}${item.text ? `. ${item.text}` : ""}`;
  if (item.kind === "email") return `${KIND_WORDS.email}: ${item.text ?? ""}`;
  return item.text ? `${KIND_WORDS[item.kind] ?? item.kind}: ${item.text}` : (KIND_WORDS[item.kind] ?? item.kind);
}

/**
 * One approval request in full, at /approvals/:id (the email's link opens here): what it is for, the amount, the vendor, who asked and when, the documents
 * linked to it, ONE history of every note, comment, change and answer, and the buttons the server says this person may use. Finance sees it inside its own frame.
 * Nothing here sends anything; approving is done on this page and never from an email.
 */
export default function ApprovalRequestPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const { data: me } = useMe();
  const query = useApprovalRequestDetail(id);
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [pick, setPick] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState({ amount: "", currency: "", vendor: "", purpose: "" });
  if (me && !APPROVALS_CAPABILITIES.some((capability) => meCan(me, capability))) return <Navigate to="/" replace />;
  const approval = query.data;
  const refresh = () => queryClient.invalidateQueries({ queryKey: getApprovalRequestDetailQueryKey(id) });
  const run = async (work: () => Promise<unknown>, done?: () => void) => {
    setBusy(true);
    try {
      await work();
      done?.();
      await refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    } finally {
      setBusy(false);
    }
  };
  const startEditing = (request: ApprovalRequest) => {
    setDraft({ amount: request.amount_cents != null ? String(request.amount_cents / 100) : "", currency: request.currency, vendor: request.vendor_is_default ? "" : (request.vendor ?? ""), purpose: request.purpose ?? "" });
    setEditing(true);
  };
  const saveEdit = (request: ApprovalRequest) =>
    run(
      () =>
        correctApprovalRequest(request.id, {
          ...(draft.amount.trim() !== "" ? { amount_cents: Math.round(Number(draft.amount) * 100) } : {}),
          currency: draft.currency.trim().length === 3 ? draft.currency.trim().toUpperCase() : request.currency,
          vendor: draft.vendor,
          description: draft.purpose,
        }),
      () => setEditing(false),
    );
  const body = (() => {
    if (query.isLoading) return <Skeleton className="h-64" />;
    if (query.error || !approval) return <ErrorState title="That request didn't load" />;
    const { event } = approval;
    const where = [event.city ?? event.location, event.date_start ? `${formatDay(event.date_start)}${event.date_end && event.date_end !== event.date_start ? ` to ${formatDay(event.date_end)}` : ""}` : null].filter(Boolean).join(" · ");
    return (
      <div className="space-y-4">
        <Card data-tour="approval-request-header">
          <CardBody className="space-y-2 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              {isFinanceRole(user?.role) ? <span className="font-medium text-fg">{event.name}</span> : <Link to={`/events/${event.id}`} className="font-medium text-fg hover:underline">{event.name}</Link>}
              <Badge tone={STATUS_TONES[approval.status] ?? "neutral"}>{approval.status.replace("_", " ")}</Badge>
              <span className="text-fg-muted">{APPROVAL_LABELS[approval.kind] ?? approval.kind}</span>
              <span className="font-medium">{approval.amount_cents != null ? money(approval.amount_cents, approval.currency) : approval.currency}</span>
            </div>
            {where ? <p className="text-xs text-fg-muted">{where}</p> : null}
            <p><span className="text-fg-muted">For: </span>{approval.purpose ?? "No purpose given"}</p>
            <p><span className="text-fg-muted">Vendor: </span>{approval.vendor ?? "Not named"}{approval.vendor_is_default ? <span className="text-fg-muted"> (the event&apos;s organiser)</span> : null}</p>
            <p className="text-xs text-fg-muted">Asked by {approval.requested_by?.name ?? "someone"} on {formatDateTime(approval.created_at)}</p>
            {approval.status === "waiting" && approval.still_needed?.length ? <p className="text-xs font-medium">Still needed: {approval.still_needed.map((person) => person.name).join(", ")}</p> : null}
            {approval.can_edit && !editing ? <Button size="sm" variant="ghost" onClick={() => startEditing(approval)}>Edit the request</Button> : null}
            {editing ? (
              <div className="flex flex-wrap items-center gap-2 border-t border-line-subtle pt-2">
                <Input aria-label="Amount" inputMode="decimal" placeholder="Amount" value={draft.amount} onChange={(event) => setDraft({ ...draft, amount: event.target.value })} className="w-28" />
                <Input aria-label="Currency" maxLength={3} value={draft.currency} onChange={(event) => setDraft({ ...draft, currency: event.target.value })} className="w-20" />
                <Input aria-label="Vendor" placeholder="Vendor (empty: the event's organiser)" value={draft.vendor} onChange={(event) => setDraft({ ...draft, vendor: event.target.value })} className="w-64" />
                <Input aria-label="Purpose" placeholder="What it's for" value={draft.purpose} onChange={(event) => setDraft({ ...draft, purpose: event.target.value })} className="w-64" />
                <Button size="sm" variant="primary" disabled={busy} onClick={() => saveEdit(approval)}>Save changes</Button>
                <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
              </div>
            ) : null}
          </CardBody>
        </Card>

        <Card data-tour="approval-request-documents">
          <CardHeader title="Linked documents" />
          <CardBody className="space-y-2 text-sm">
            {approval.linked_documents?.length ? (
              <ul className="space-y-1">
                {approval.linked_documents.map((file) => (
                  <li key={file.id}>
                    {file.url ? <a href={file.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">{file.filename}<ExternalLink className="size-3" /></a> : file.filename}
                    <span className="text-xs text-fg-muted"> · {DOC_KIND_LABELS[file.kind] ?? file.kind}</span>
                  </li>
                ))}
              </ul>
            ) : <p className="text-fg-muted">No documents are linked to this request yet.</p>}
            {approval.can_link && approval.available_documents?.length ? (
              <div className="flex flex-wrap items-center gap-2 border-t border-line-subtle pt-2">
                <Select aria-label="Document to link" value={pick} onChange={(event) => setPick(event.target.value)} className="w-64">
                  <option value="">Link a document of this event</option>
                  {approval.available_documents.map((file) => <option key={file.id} value={file.id}>{file.filename}</option>)}
                </Select>
                <Button size="sm" variant="ghost" disabled={busy || !pick} onClick={() => run(() => linkApprovalDocument(approval.id, { document_id: pick }), () => setPick(""))}>Link a document</Button>
              </div>
            ) : null}
          </CardBody>
        </Card>

        <Card data-tour="approval-request-history">
          <CardHeader title="History" />
          <CardBody className="space-y-2 text-sm">
            <ol className="space-y-2">
              {approval.history?.map((item) => (
                <li key={`${item.kind}-${item.id}`} className="whitespace-pre-line">
                  {item.kind === "email_reply" ? (
                    <>
                      <span className="font-medium">Note by email from {item.by?.name ?? "someone"}</span> <span className="text-xs text-fg-subtle">{formatDateTime(item.at)}</span>
                      <br />
                      <span>{item.text}</span>
                      {item.hint ? <span className="mt-0.5 block text-xs text-fg-muted">{item.hint}</span> : null}
                    </>
                  ) : (
                    <>
                      <span className="font-medium">{item.by?.name ?? "Someone"}</span> <span className="text-xs text-fg-subtle">{formatDateTime(item.at)}</span>
                      <br />
                      <span className={item.kind === "email" || item.kind === "change" ? "text-fg-muted" : undefined}>{historyWords(item)}</span>
                    </>
                  )}
                </li>
              ))}
            </ol>
            <div className="space-y-2 border-t border-line-subtle pt-2">
              <Textarea aria-label="Add a note" placeholder="Add a note" value={note} onChange={(event) => setNote(event.target.value)} rows={2} />
              <Button size="sm" variant="ghost" disabled={busy || !note.trim()} onClick={() => run(() => addApprovalNote(approval.id, { text: note.trim() }), () => setNote(""))}>Add a note</Button>
            </div>
          </CardBody>
        </Card>

        {approval.can_decide ? (
          <Card data-tour="approval-request-decide">
            <CardBody className="flex flex-wrap items-center gap-2 text-sm">
              <Input aria-label="Reason" placeholder="Reason (needed to reject, ask or change)" value={reason} onChange={(event) => setReason(event.target.value)} className="max-w-xs" />
              {decisionsFor(approval.kind).map((decision) => (
                <Button key={decision} size="sm" variant={decision === "approve" || decision === "go" ? "primary" : "ghost"} disabled={busy || (NEEDS_REASON.has(decision) && !reason.trim())}
                  onClick={() => run(() => decideFromTheApprovalsPage(approval.id, { decision: decision as "approve", reason: reason.trim() || null }), () => setReason(""))}>
                  {DECISION_LABELS[decision]}
                </Button>
              ))}
            </CardBody>
          </Card>
        ) : null}
      </div>
    );
  })();
  return (
    <Page>
      <PageHeader title="Approval request" description="What it is for, who asked, the documents and one history. Approving, rejecting or asking for more information is done here, never from an email." actions={<Link to="/approvals" className="inline-flex items-center gap-1 text-sm text-accent hover:underline"><ArrowLeft className="size-4" />All approvals</Link>} />
      {body}
    </Page>
  );
}

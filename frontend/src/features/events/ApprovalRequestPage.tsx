import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";

import { addApprovalNote, correctApprovalRequest, decideFromTheApprovalsPage, getApprovalRequestDetailQueryKey, linkApprovalDocument, useApprovalRequestDetail } from "@/shared/api/generated/events/events";
import type { ApprovalRequest, HistoryItem } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { meCan } from "@/shared/session/can";
import { useAuth } from "@/shared/session/auth";
import { useMe } from "@/shared/session/me";
import { APPROVALS_CAPABILITIES, isFinanceRole } from "@/shared/session/roles";
import { Badge, Button, ErrorState, Field, Input, Page, PageHeader, SectionNav, Select, Skeleton, Textarea, toast } from "@/shared/ui";
import { amountText, currencyChoices, FoldSection, useNeedsReason, when } from "./approvalParts";
import { APPROVAL_LABELS, decisionLabel, decisionsFor, DOC_KIND_LABELS, needsReason, STATUS_TONES } from "./labels";

const KIND_WORDS: Record<string, string> = { ask: "Asked", note: "Note", comment: "Comment", document: "Linked a document", change: "Changed", email: "Email queued", email_reply: "Email", decision: "Answered" };
const DECISION_TONES: Record<string, "success" | "danger" | "warning" | "info"> = { approve: "success", go: "success", reject: "danger", no_go: "danger", more_info: "warning", go_with_changes: "warning" };
const SHORT_HISTORY = 5;

/** A history line: the badge says what kind it is, the text is what was said, with a plain fallback when nothing was written. */
function historyWords(item: HistoryItem): string {
  if (item.kind === "decision") return item.text ?? "";
  if (item.text) return item.text;
  if (item.kind === "email") return "An approval email was queued for this request.";
  return "";
}

function historyBadge(item: HistoryItem, kind: string): { label: string; tone: "neutral" | "success" | "danger" | "warning" | "info" } {
  if (item.kind === "decision") return { label: item.decision ? decisionLabel(kind, item.decision) : "Answered", tone: DECISION_TONES[item.decision ?? ""] ?? "neutral" };
  return { label: KIND_WORDS[item.kind] ?? item.kind, tone: item.kind === "ask" ? "info" : "neutral" };
}

/**
 * One approval request in full, at /approvals/:id (the email's link opens here): the summary and the answer bar first, then folding sections (Details, Documents, History, Notes)
 * with a jump bar. The history is ONE timeline of every note, comment, change and answer. Finance sees it inside its own frame.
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
  const [showAll, setShowAll] = useState(false);
  const [folds, setFolds] = useState<Record<string, boolean>>({});
  const why = useNeedsReason(id, reason);
  const say = useNeedsReason(`${id}-note`, note);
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
    setFolds((current) => ({ ...current, details: true }));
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
    if (query.error || !approval) return <ErrorState title="That request didn't load" description="Check your connection and try again." action={<Button size="sm" variant="secondary" onClick={() => query.refetch?.()}>Try again</Button>} />;
    const { event } = approval;
    const where = [event.city ?? event.location, event.date_start ? `${formatDay(event.date_start)}${event.date_end && event.date_end !== event.date_start ? ` to ${formatDay(event.date_end)}` : ""}` : null].filter(Boolean).join(" · ");
    const history = approval.history ?? [];
    const documents = approval.linked_documents ?? [];
    const notes = history.filter((item) => item.kind === "note" || item.kind === "comment").length;
    const isOpen = (key: string, fallback = true) => folds[key] ?? fallback;
    const toggle = (key: string, fallback = true) => () => setFolds((current) => ({ ...current, [key]: !(current[key] ?? fallback) }));
    const unfold = (key: string) => () => setFolds((current) => ({ ...current, [key]: true }));
    const historyOpen = isOpen("history", history.length <= SHORT_HISTORY);
    const shown = showAll || history.length <= SHORT_HISTORY ? history : history.slice(-SHORT_HISTORY);
    const needed = approval.status === "waiting" && approval.still_needed?.length ? approval.still_needed.map((person) => person.name).join(", ") : null;
    const reasonNeeded = decisionsFor(approval.kind).some((decision) => needsReason(approval.kind, decision));
    const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;
    return (
      <div className="w-full min-w-0 space-y-4 px-4 py-4 md:px-6">
        <section data-tour="approval-request-header" className="min-w-0 space-y-2 rounded-lg border border-line bg-surface px-4 py-3 text-sm" aria-label="Summary">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <Badge tone="neutral">{APPROVAL_LABELS[approval.kind] ?? approval.kind}</Badge>
            <Badge tone={STATUS_TONES[approval.status] ?? "neutral"}>{approval.status.replace("_", " ")}</Badge>
            <span className={approval.amount_cents != null ? "ml-auto text-lg font-semibold" : "ml-auto text-fg-muted"}>{amountText(approval.amount_cents, approval.currency)}</span>
          </div>
          {where ? <p className="text-xs break-words text-fg-muted">{where}</p> : null}
          <p className="text-xs break-words text-fg-muted">Asked by {approval.requested_by?.name ?? "someone"}, {when(approval.created_at)}</p>
        </section>

        <section data-tour="approval-request-decide" aria-label="Your answer" className="min-w-0 space-y-2 rounded-lg border border-line bg-surface px-4 py-3 text-sm">
          {approval.status === "waiting" ? (
            <p className="font-medium break-words">{needed ? `Waiting for ${needed}` : "Waiting for an answer"}</p>
          ) : (
            <p className="font-medium break-words">This request is {approval.status.replace("_", " ")}.</p>
          )}
          {approval.can_decide ? (
            <>
              <Field label="Reason" hint={approval.kind === "qualification" ? "Needed for every answer on a qualification: Go, Go small, Skip or more information. Only the CEO answers it; everyone else can comment." : reasonNeeded ? "Optional to approve or go. Needed to reject, ask for more information or go with changes." : "Optional."}>
                <Textarea ref={why.box} placeholder="Why, in a few words" value={reason} onChange={(event) => { setReason(event.target.value); why.clear(); }} rows={2} />
              </Field>
              <div className="flex flex-wrap items-start gap-2">
                {decisionsFor(approval.kind).map((decision) => {
                  const required = needsReason(approval.kind, decision);
                  const send = () => run(() => decideFromTheApprovalsPage(approval.id, { decision: decision as "approve", reason: reason.trim() || null }), () => setReason(""));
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
            </>
          ) : approval.status === "waiting" ? (
            <p className="text-xs text-fg-muted">Only the people named above can answer. You can add a note below.</p>
          ) : null}
        </section>

        <SectionNav
          label="Sections of this request"
          sections={[
            { key: "approval-details", label: "Details", onSelect: unfold("details") },
            { key: "approval-documents", label: "Documents", count: documents.length || undefined, onSelect: unfold("documents") },
            { key: "approval-history", label: "History", count: history.length || undefined, onSelect: unfold("history") },
            { key: "approval-notes", label: "Notes", count: notes || undefined, onSelect: unfold("notes") },
          ]}
        />

        <FoldSection id="approval-details" title="Details" open={isOpen("details")} onToggle={toggle("details")}>
          <p className="break-words"><span className="text-fg-muted">For: </span>{approval.purpose ?? "No purpose given"}</p>
          <p className="break-words"><span className="text-fg-muted">Vendor: </span>{approval.vendor ?? "Not named"}{approval.vendor_is_default ? <span className="text-fg-muted"> (the event&apos;s organiser)</span> : null}</p>
          {approval.can_edit && !editing ? <Button size="sm" variant="secondary" onClick={() => startEditing(approval)}>Edit the request</Button> : null}
          {editing ? (
            <div className="space-y-3 border-t border-line-subtle pt-3">
              <Field label="Amount" hint="Leave empty for no amount."><Input inputMode="decimal" value={draft.amount} onChange={(event) => setDraft({ ...draft, amount: event.target.value })} /></Field>
              <Field label="Currency">
                <Select value={draft.currency} onChange={(event) => setDraft({ ...draft, currency: event.target.value })}>
                  {currencyChoices(draft.currency).map((code) => <option key={code} value={code}>{code}</option>)}
                </Select>
              </Field>
              <Field label="Vendor" hint="Empty means the event's organiser."><Input value={draft.vendor} onChange={(event) => setDraft({ ...draft, vendor: event.target.value })} /></Field>
              <Field label="Purpose"><Textarea rows={3} value={draft.purpose} onChange={(event) => setDraft({ ...draft, purpose: event.target.value })} /></Field>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="primary" disabled={busy} onClick={() => saveEdit(approval)}>Save changes</Button>
                <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
              </div>
            </div>
          ) : null}
        </FoldSection>

        <FoldSection id="approval-documents" title="Documents" tour="approval-request-documents" count={plural(documents.length, "document")} open={isOpen("documents")} onToggle={toggle("documents")}>
          {documents.length ? (
            <ul className="space-y-1.5">
              {documents.map((file) => (
                <li key={file.id} className="min-w-0 break-all">
                  {file.url ? <a href={file.url} target="_blank" rel="noreferrer" className="inline-flex items-start gap-1 text-accent hover:underline">{file.filename}<ExternalLink className="mt-1 size-3 shrink-0" /></a> : file.filename}
                  <span className="text-xs text-fg-muted"> · {DOC_KIND_LABELS[file.kind] ?? file.kind}</span>
                </li>
              ))}
            </ul>
          ) : <p className="text-fg-muted">No documents are linked to this request yet.</p>}
          {approval.can_link && approval.available_documents?.length ? (
            <div className="space-y-2 border-t border-line-subtle pt-3">
              <Field label="Document to link">
                <Select value={pick} onChange={(event) => setPick(event.target.value)}>
                  <option value="">Choose a document of this event</option>
                  {approval.available_documents.map((file) => <option key={file.id} value={file.id}>{file.filename}</option>)}
                </Select>
              </Field>
              <Button size="sm" variant="secondary" disabled={busy || !pick} onClick={() => run(() => linkApprovalDocument(approval.id, { document_id: pick }), () => setPick(""))}>Link a document</Button>
            </div>
          ) : null}
        </FoldSection>

        <FoldSection id="approval-history" title="History" tour="approval-request-history" count={plural(history.length, "entry").replace("entrys", "entries")} open={historyOpen} onToggle={toggle("history", history.length <= SHORT_HISTORY)}>
          {history.length === 0 ? <p className="text-fg-muted">Nothing has happened on this request yet.</p> : null}
          <ol className="space-y-3">
            {shown.map((item) => {
              const badge = historyBadge(item, approval.kind);
              const words = historyWords(item);
              return (
                <li key={`${item.kind}-${item.id}`} className="min-w-0 whitespace-pre-line break-words">
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                    <Badge tone={badge.tone}>{badge.label}</Badge>
                    <span className="font-medium">{item.kind === "email_reply" ? `Note by email from ${item.by?.name ?? "someone"}` : item.by?.name ?? "System"}</span>
                    <span className="text-xs text-fg-subtle">{when(item.at)}</span>
                  </span>
                  {words ? <span className={item.kind === "email" || item.kind === "change" ? "mt-0.5 block text-fg-muted" : "mt-0.5 block"}>{words}</span> : null}
                  {item.kind === "email_reply" && item.hint ? <span className="mt-0.5 block text-xs text-fg-muted">{item.hint}</span> : null}
                </li>
              );
            })}
          </ol>
          {history.length > SHORT_HISTORY ? <Button size="sm" variant="ghost" onClick={() => setShowAll(!showAll)}>{showAll ? "Show only the latest 5" : `Show all ${history.length} entries`}</Button> : null}
        </FoldSection>

        <FoldSection id="approval-notes" title="Notes" count={plural(notes, "note")} open={isOpen("notes")} onToggle={toggle("notes")}>
          <Field label="Add a note" hint="A note is not a yes or a no and does not change the request.">
            <Textarea ref={say.box} placeholder="Write a note" value={note} onChange={(event) => { setNote(event.target.value); say.clear(); }} rows={3} />
          </Field>
          <div className="flex flex-col items-start gap-1">
            <Button size="sm" variant="secondary" disabled={busy} {...say.aria("note", true)} onClick={say.guard("note", () => run(() => addApprovalNote(approval.id, { text: note.trim() }), () => setNote("")))}>Post note</Button>
            {say.hint("note")}
          </div>
        </FoldSection>
      </div>
    );
  })();
  const title = approval ? (isFinanceRole(user?.role) ? approval.event.name : <Link to={`/events/${approval.event.id}`} className="hover:underline">{approval.event.name}</Link>) : "Approval request";
  return (
    <Page>
      <PageHeader
        eyebrow={<Link to="/approvals" className="inline-flex items-center gap-1 font-medium text-accent hover:underline"><ArrowLeft className="size-3.5" />All approvals</Link>}
        title={<span className="block whitespace-normal break-words">{title}</span>}
        description={approval ? `${APPROVAL_LABELS[approval.kind] ?? approval.kind} request. Approving, rejecting or asking for more information is done here, never from an email.` : undefined}
      />
      {body}
    </Page>
  );
}

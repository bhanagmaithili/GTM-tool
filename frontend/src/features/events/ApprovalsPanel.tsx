import { ChevronDown, ChevronRight } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";

import { askEventApproval, commentOnEventApproval, decideEventApproval, withdrawEventApproval } from "@/shared/api/generated/events/events";
import type { ApprovalView, EventDetail } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, CardHeader, Field, Input, Select, Textarea, toast } from "@/shared/ui";
import { APPROVAL_LABELS, decisionLabel, decisionsFor, money, needsReason, STATUS_TONES } from "./labels";

const CURRENCIES = ["USD", "GBP", "INR", "EUR"];
const OPEN = new Set(["waiting", "more_info"]);
const buttonLabel = (kind: string, decision: string): string => (decision === "more_info" ? "More info" : decisionLabel(kind, decision));

/** "some_new_kind" becomes "Some new kind", for a word the screen has no label for. */
const words = (value: string): string => {
  const text = value.replace(/[_-]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
};
const kindLabel = (kind: string) => APPROVAL_LABELS[kind] ?? words(kind);
const statusLabel = (status: string) => (status === "more_info" ? "More info needed" : words(status));
const amountText = (cents: number | null | undefined, currency: string | null | undefined): string => {
  if (cents == null) return "No amount";
  try {
    return money(cents, currency || "USD");
  } catch {
    return `${currency ?? ""} ${(cents / 100).toLocaleString()}`.trim();
  }
};

/** Whole units like "1200" or "1,200.50" as cents; null when it is not a plain amount. */
function toCents(text: string): number | null {
  const clean = text.replace(/[,\s]/g, "");
  return /^\d+(\.\d{1,2})?$/.test(clean) ? Math.round(Number(clean) * 100) : null;
}

/** The currencies to pick from: the usual ones, the event's own, and whatever is already chosen so the box is never blank. */
const currencyOptions = (...extra: string[]): string[] => Array.from(new Set([...extra.filter(Boolean), ...CURRENCIES]));

const When = ({ value, relative }: { value: string; relative?: boolean }) => <time dateTime={value} title={formatDateTime(value)}>{relative ? formatRelative(value) : formatDateTime(value)}</time>;

function Request({ approval, canEdit, organiser, run }: { approval: ApprovalView; canEdit: boolean; organiser?: string | null; run: (work: () => Promise<EventDetail>) => Promise<void> }) {
  const open = OPEN.has(approval.status);
  const [expanded, setExpanded] = useState(open);
  const [history, setHistory] = useState(false);
  const [reason, setReason] = useState("");
  const [confirming, setConfirming] = useState(false);
  const decisions = approval.decisions ?? [];
  const names = (approval.waiting_on ?? []).map((person) => person.name).join(", ");
  const trimmed = reason.trim();
  const box = useRef<HTMLTextAreaElement>(null);
  const [needed, setNeeded] = useState<string | null>(null);
  // A button that needs a reason stays solid; pressed with an empty box it sends nothing, says why and moves to the box.
  const guard = (key: string, send: () => void) => () => {
    if (!trimmed) {
      setNeeded(key);
      box.current?.focus();
      return;
    }
    send();
  };
  const hintId = (key: string) => `${approval.id}-need-${key}`;
  const hint = (key: string) => (needed === key && !trimmed ? <p id={hintId(key)} role="alert" className="text-xs font-medium text-danger">Add a reason to use this</p> : null);
  const aria = (key: string, required: boolean) => (required ? { "aria-disabled": !trimmed, "aria-describedby": needed === key && !trimmed ? hintId(key) : undefined } : {});
  const title = (
    <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
      <span className="font-medium break-words">{kindLabel(approval.kind)}</span>
      {approval.amount_cents != null ? <span className="font-medium">{amountText(approval.amount_cents, approval.currency)}</span> : null}
      <Badge tone={STATUS_TONES[approval.status] ?? "neutral"}>{statusLabel(approval.status)}</Badge>
    </span>
  );
  return (
    <div data-testid="approval-request" className="min-w-0 rounded-md border border-line-subtle text-sm">
      {open ? <div className="px-3 pt-3">{title}</div> : (
        <button type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)} className="flex w-full min-w-0 items-start gap-2 px-3 py-2 text-left">
          {expanded ? <ChevronDown className="mt-0.5 size-4 shrink-0" aria-hidden /> : <ChevronRight className="mt-0.5 size-4 shrink-0" aria-hidden />}
          <span className="min-w-0 flex-1">{title}<span className="block text-xs text-fg-muted">{approval.decided_at ? <>Decided <When value={approval.decided_at} relative /></> : <>Asked <When value={approval.created_at} relative /></>}</span></span>
        </button>
      )}
      {expanded ? (
        <div className="min-w-0 space-y-2 px-3 pb-3 pt-2">
          <p className="text-xs text-fg-muted">Asked by {approval.requested_by?.name ?? "someone"}, <When value={approval.created_at} relative />{approval.mode === "all" ? ". Everyone listed must say yes, in any order" : ""}</p>
          <p className="text-xs text-fg-muted break-words">Vendor: {approval.vendor || organiser || "the event's organiser"}</p>
          {approval.status === "waiting" ? <p data-testid="still-needed" className="text-xs font-medium break-words">Waiting for {names || "an approver"}</p> : null}
          {approval.description ? <p className="break-words">{approval.description}</p> : null}
          {approval.note ? <p className="whitespace-pre-line break-words text-fg-muted">{approval.note}</p> : null}
          <Link to={`/approvals/${approval.id}`} className="inline-block text-xs font-medium text-accent hover:underline">Open the request</Link>
          {approval.can_decide || canEdit ? (
            <div data-testid="decision-bar" className="space-y-2 rounded-md bg-surface-overlay p-2">
              <Field label="Reason or comment" hint={approval.can_decide ? "Optional when you say Go. Needed to say No go, Go with changes or More info." : undefined}>
                <Textarea ref={box} rows={2} value={reason} onChange={(event) => { setReason(event.target.value); setNeeded(null); }} />
              </Field>
              <div className="grid grid-cols-1 gap-2 sm:flex sm:flex-wrap">
                {approval.can_decide && open
                  ? decisionsFor(approval.kind).map((decision) => {
                      const required = needsReason(approval.kind, decision);
                      const send = () => run(async () => { const next = await decideEventApproval(approval.id, { decision: decision as "approve", reason: reason || null }); setReason(""); return next; });
                      return (
                        <div key={decision} className="flex flex-col gap-1">
                          <Button size="sm" variant={decision === "approve" || decision === "go" ? "primary" : decision === "reject" || decision === "no_go" ? "danger" : "secondary"} className="h-auto min-h-7 whitespace-normal py-1" {...aria(decision, required)} onClick={required ? guard(decision, send) : send}>
                            {buttonLabel(approval.kind, decision)}
                          </Button>
                          {hint(decision)}
                        </div>
                      );
                    })
                  : null}
                {canEdit ? (
                  <div className="flex flex-col gap-1">
                    <Button size="sm" variant="secondary" {...aria("comment", true)} onClick={guard("comment", () => run(async () => { const next = await commentOnEventApproval(approval.id, { text: trimmed }); setReason(""); return next; }))}>Comment</Button>
                    {hint("comment")}
                  </div>
                ) : null}
              </div>
            </div>
          ) : null}
          {canEdit && open ? (
            confirming ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs">Withdraw this request?</span>
                <Button size="sm" variant="danger" onClick={() => run(() => withdrawEventApproval(approval.id))}>Yes, withdraw</Button>
                <Button size="sm" variant="secondary" onClick={() => setConfirming(false)}>Keep it</Button>
              </div>
            ) : <Button size="sm" variant="secondary" onClick={() => setConfirming(true)}>Withdraw</Button>
          ) : null}
          {decisions.length ? (
            <div className="border-t border-line-subtle pt-2">
              <button type="button" aria-expanded={history} onClick={() => setHistory(!history)} className="flex items-center gap-1 text-xs font-medium text-fg-muted hover:text-fg">
                {history ? <ChevronDown className="size-3.5" aria-hidden /> : <ChevronRight className="size-3.5" aria-hidden />}
                History ({decisions.length})
              </button>
              {history ? (
                <ul className="mt-1 space-y-1">
                  {decisions.map((decision, index) => (
                    <li key={index} className="break-words text-xs text-fg-muted">
                      <span className="font-medium text-fg">{decision.decided_by?.name ?? "Someone"}</span>: {decisionLabel(approval.kind, decision.decision)}{decision.reason ? `. ${decision.reason}` : ""} (<When value={decision.decided_at} />)
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** The three gates and the small requests (booth, shipping, gifts, travel). Whose turn it is comes from Events settings. */
export function ApprovalsPanel({ eventId, canEdit, approvals, onChange, currency: eventCurrency = "USD", organiser }: { eventId: string; canEdit: boolean; currency?: string; organiser?: string | null; approvals: ApprovalView[]; onChange: (next: EventDetail) => void }) {
  const [kind, setKind] = useState("expense");
  const [amount, setAmount] = useState("");
  const [description, setDescription] = useState("");
  const [note, setNote] = useState("");
  const [vendor, setVendor] = useState("");
  const [currency, setCurrency] = useState(eventCurrency);
  const [errors, setErrors] = useState<{ amount?: string; description?: string }>({});
  const run = async (work: () => Promise<EventDetail>) => {
    try {
      onChange(await work());
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    }
  };
  const ask = () => {
    const cents = amount.trim() ? toCents(amount) : null;
    const next = {
      amount: amount.trim() && cents == null ? "Enter the amount as a number, like 1200 or 1200.50." : undefined,
      description: kind === "expense" && !description.trim() ? "Say what the small request is for." : undefined,
    };
    setErrors(next);
    if (next.amount || next.description) return;
    return run(async () => {
      const result = await askEventApproval(eventId, { kind: kind as "expense", amount_cents: cents, currency: cents != null && currency.trim().length === 3 ? currency.trim().toUpperCase() : null, description: description.trim() || null, note: note.trim() || null, vendor: vendor.trim() || null });
      setAmount("");
      setVendor("");
      setDescription("");
      setNote("");
      return result;
    });
  };
  // Waiting first, then answered ones, each group keeping the server's order.
  const ordered = [...approvals].sort((a, b) => Number(!OPEN.has(a.status)) - Number(!OPEN.has(b.status)));
  const waiting = approvals.filter((approval) => OPEN.has(approval.status)).length;
  return (
    <Card data-tour="event-approvals" className="min-w-0">
      <CardHeader title={<span data-testid="approvals-title">Approvals ({approvals.length})</span>} actions={waiting ? <Badge tone="info">{waiting} waiting</Badge> : undefined} />
      <CardBody className="min-w-0 space-y-3">
        {approvals.length === 0 ? <p className="text-sm text-fg-muted">Nothing has been asked for yet.</p> : null}
        {ordered.map((approval) => <Request key={approval.id} approval={approval} canEdit={canEdit} organiser={organiser} run={run} />)}
        {canEdit ? (
          <form data-testid="ask-form" noValidate onSubmit={(event) => { event.preventDefault(); void ask(); }} className="grid grid-cols-1 gap-3 border-t border-line-subtle pt-3">
            <h3 className="text-sm font-medium">Ask for an approval</h3>
            <Field label="What to ask for">
              <Select value={kind} onChange={(event) => setKind(event.target.value)}>
                {Object.entries(APPROVAL_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                {kind in APPROVAL_LABELS ? null : <option value={kind}>{words(kind)}</option>}
              </Select>
            </Field>
            <div className="grid grid-cols-1 gap-3">
              <Field label="Amount" error={errors.amount} hint="Whole units, for example 1200">
                <Input inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} />
              </Field>
              <Field label="Currency">
                <Select value={currency} onChange={(event) => setCurrency(event.target.value)}>
                  {currencyOptions(eventCurrency, currency).map((code) => <option key={code} value={code}>{code}</option>)}
                </Select>
              </Field>
            </div>
            <Field label="What for" error={errors.description} hint={kind === "expense" ? "Needed for a small request" : undefined}>
              <Input value={description} onChange={(event) => setDescription(event.target.value)} />
            </Field>
            <Field label="Vendor" hint={organiser ? `Leave empty to use ${organiser}` : "Who gets paid"}>
              <Input value={vendor} onChange={(event) => setVendor(event.target.value)} />
            </Field>
            <Field label="Note">
              <Textarea rows={2} value={note} onChange={(event) => setNote(event.target.value)} />
            </Field>
            <Button type="submit" size="sm" variant="primary" className="w-full sm:w-auto sm:self-start">Ask</Button>
          </form>
        ) : null}
      </CardBody>
    </Card>
  );
}

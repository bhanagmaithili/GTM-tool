import { useState } from "react";

import { askEventApproval, decideEventApproval, withdrawEventApproval } from "@/shared/api/generated/events/events";
import type { ApprovalView, EventDetail } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, Card, CardBody, CardHeader, Input, Select, toast } from "@/shared/ui";
import { APPROVAL_LABELS, DECISION_LABELS, money, NEEDS_REASON } from "./labels";

const TONES: Record<string, "neutral" | "success" | "danger" | "warning" | "info"> = { waiting: "info", more_info: "warning", approved: "success", rejected: "danger", withdrawn: "neutral" };

/** The three gates and the small requests (booth, shipping, gifts, travel). Whose turn it is comes from Events settings. */
export function ApprovalsPanel({ eventId, canEdit, approvals, onChange }: { eventId: string; canEdit: boolean; approvals: ApprovalView[]; onChange: (next: EventDetail) => void }) {
  const [kind, setKind] = useState("expense");
  const [amount, setAmount] = useState("");
  const [description, setDescription] = useState("");
  const [note, setNote] = useState("");
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const run = async (work: () => Promise<EventDetail>) => {
    try {
      onChange(await work());
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save.");
    }
  };
  const ask = () =>
    run(async () => {
      const next = await askEventApproval(eventId, { kind: kind as "expense", amount_cents: amount ? Math.round(Number(amount) * 100) : null, description: description || null, note: note || null });
      setAmount("");
      setDescription("");
      setNote("");
      return next;
    });
  return (
    <Card data-tour="event-approvals">
      <CardHeader title="Approvals" />
      <CardBody className="space-y-3">
        {approvals.length === 0 ? <p className="text-sm text-fg-muted">Nothing has been asked for yet.</p> : null}
        {approvals.map((approval) => (
          <div key={approval.id} className="rounded-md border border-line-subtle p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{APPROVAL_LABELS[approval.kind] ?? approval.kind}</span>
              <Badge tone={TONES[approval.status] ?? "neutral"}>{approval.status.replace("_", " ")}</Badge>
              {approval.amount_cents != null ? <span>{money(approval.amount_cents, approval.currency)}</span> : null}
              {approval.status === "waiting" && approval.waiting_on?.length ? <span className="text-fg-muted">waiting on {approval.waiting_on.map((person) => person.name).join(", ")}</span> : null}
            </div>
            {approval.description ? <p>{approval.description}</p> : null}
            {approval.note ? <p className="whitespace-pre-line text-fg-muted">{approval.note}</p> : null}
            {approval.decisions?.map((decision, index) => (
              <p key={index} className="text-xs text-fg-muted">{decision.decided_by?.name ?? "Someone"}: {DECISION_LABELS[decision.decision] ?? decision.decision}{decision.reason ? `. ${decision.reason}` : ""}</p>
            ))}
            {approval.can_decide ? (
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <Input aria-label="Reason" placeholder="Reason (needed to reject, ask or change)" value={reasons[approval.id] ?? ""} onChange={(event) => setReasons({ ...reasons, [approval.id]: event.target.value })} className="max-w-xs" />
                {(approval.kind === "expense" ? ["approve", "reject", "more_info"] : ["go", "go_with_changes", "no_go", "more_info"]).map((decision) => (
                  <Button key={decision} size="sm" variant={decision === "approve" || decision === "go" ? "primary" : "ghost"} disabled={NEEDS_REASON.has(decision) && !(reasons[approval.id] ?? "").trim()}
                    onClick={() => run(() => decideEventApproval(approval.id, { decision: decision as "approve", reason: reasons[approval.id] || null }))}>
                    {DECISION_LABELS[decision]}
                  </Button>
                ))}
              </div>
            ) : null}
            {canEdit && (approval.status === "waiting" || approval.status === "more_info") ? <Button size="sm" variant="ghost" className="mt-2" onClick={() => run(() => withdrawEventApproval(approval.id))}>Withdraw</Button> : null}
          </div>
        ))}
        {canEdit ? (
          <div className="flex flex-wrap items-center gap-2 border-t border-line-subtle pt-3">
            <Select aria-label="What to ask for" value={kind} onChange={(event) => setKind(event.target.value)} className="w-44">
              {Object.entries(APPROVAL_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </Select>
            <Input aria-label="Amount" inputMode="decimal" placeholder="Amount" value={amount} onChange={(event) => setAmount(event.target.value)} className="w-28" />
            <Input aria-label="What for" placeholder="What it's for" value={description} onChange={(event) => setDescription(event.target.value)} className="w-56" />
            <Input aria-label="Note" placeholder="Note" value={note} onChange={(event) => setNote(event.target.value)} className="w-56" />
            <Button size="sm" variant="primary" disabled={kind === "expense" && !description.trim()} onClick={ask}>Ask</Button>
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}

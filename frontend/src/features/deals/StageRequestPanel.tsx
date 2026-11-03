import { Clock } from "lucide-react";
import { useState } from "react";

import { useAskToMove, useDeclineMove, useWithdrawMove } from "@/shared/api/generated/meddpicc/meddpicc";
import type { Readiness } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Button, Textarea, toast } from "@/shared/ui";

const SHORTEST = 10;

interface Props {
  dealId: string;
  readiness: Readiness;
  /** The Head of Sales letting the waiting request through: the move itself. */
  onApprove?: (requestId: string, note: string) => void;
  /** The Head of Sales or an admin moving it although it's short. */
  onMoveAnyway?: (reason: string) => void;
  busy?: boolean;
  onChanged: () => void;
}

function failed(error: unknown) {
  toast.error(isApiError(error) ? error.message : "That didn't go through");
}

/** A request waiting on the Head of Sales, or asking for one, or (for the Head of Sales and admins) moving it anyway. */
export function StageRequestPanel({ dealId, readiness, onApprove, onMoveAnyway, busy, onChanged }: Props) {
  const [reason, setReason] = useState("");
  const [open, setOpen] = useState(false);
  const ask = useAskToMove({ mutation: { onSuccess: () => { toast.success("Asked the Head of Sales", { description: "You'll hear back by the bell and email." }); onChanged(); }, onError: failed } });
  const decline = useDeclineMove({ mutation: { onSuccess: () => { toast.success("Declined", { description: "The AE has been told what to do first." }); onChanged(); }, onError: failed } });
  const withdraw = useWithdrawMove({ mutation: { onSuccess: () => { toast.success("Request withdrawn"); onChanged(); }, onError: failed } });
  const request = readiness.request;

  if (request) {
    return (
      <div className="flex flex-col gap-2 rounded-lg border border-accent/40 bg-accent/5 p-3" data-tour="stage-request">
        <p className="flex items-start gap-1.5 text-sm text-fg">
          <Clock aria-hidden className="mt-0.5 size-4 shrink-0 text-accent" />
          <span>
            <span className="font-medium">Waiting on the Head of Sales</span>: {request.requested_by?.name ?? "The AE"} asked {formatRelative(request.created_at)} to move it to {request.to_label}.
          </span>
        </p>
        <p className="text-sm text-fg">“{request.reason}”</p>
        {request.missing.length ? <p className="text-xs text-fg-muted">Short of: {request.missing.join("; ")}</p> : null}
        {readiness.can_approve ? (
          <>
            <Textarea aria-label="Note for the AE" data-tour="stage-request-note" placeholder="A note for the AE: needed to decline, optional to approve." value={reason} onChange={(event) => setReason(event.target.value)} />
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="primary" data-tour="stage-request-approve" loading={busy} disabled={!onApprove} onClick={() => onApprove?.(request.id, reason.trim())}>
                Approve and move to {request.to_label}
              </Button>
              <Button size="sm" loading={decline.isPending} disabled={reason.trim().length < 3} onClick={() => decline.mutate({ requestId: request.id, data: { note: reason.trim() } })}>
                Decline
              </Button>
            </div>
          </>
        ) : (
          <Button size="sm" className="self-start" loading={withdraw.isPending} onClick={() => withdraw.mutate({ requestId: request.id })}>
            Withdraw the request
          </Button>
        )}
      </div>
    );
  }
  if (readiness.ready || (!readiness.can_ask && !readiness.can_move_anyway)) return null;
  const anyway = readiness.can_move_anyway;
  if (!open) {
    return anyway ? (
      <Button size="sm" className="self-start" data-tour="move-anyway" onClick={() => setOpen(true)}>
        Move anyway…
      </Button>
    ) : (
      <Button size="sm" className="self-start" data-tour="ask-head-of-sales" onClick={() => setOpen(true)}>
        Ask the Head of Sales…
      </Button>
    );
  }
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <span className="text-sm font-medium text-fg">{anyway ? `Move it to ${readiness.stage_label} anyway` : `Ask the Head of Sales to let it move to ${readiness.stage_label}`}</span>
      <Textarea
        aria-label={anyway ? "Why it should move anyway" : "Why it should move"}
        data-tour="stage-request-reason"
        placeholder={anyway ? "Why it moves although it's short. It's kept with the move." : "Why it should move although it's short. The Head of Sales sees what's missing too."}
        value={reason}
        onChange={(event) => setReason(event.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          variant="primary"
          data-tour="stage-request-send"
          loading={ask.isPending || busy}
          disabled={reason.trim().length < SHORTEST}
          onClick={() => (anyway ? onMoveAnyway?.(reason.trim()) : ask.mutate({ dealId, data: { to_stage: readiness.stage, reason: reason.trim() } }))}
        >
          {anyway ? "Move anyway" : "Send to the Head of Sales"}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
          Not now
        </Button>
      </div>
    </div>
  );
}

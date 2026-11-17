import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { referenceMarketing, type ReferenceRequestRow } from "@/features/advocacy/referenceApi";
import { formatDate } from "@/shared/lib/format";
import { Badge, Button, EmptyState, toast } from "@/shared/ui";
import { REQUEST_STATUS } from "./labels";

function Log({ id }: { id: string }) {
  const detail = useQuery({ queryKey: ["reference-request", id], queryFn: () => referenceMarketing.detail(id) });
  if (detail.isLoading) return <p className="text-xs text-fg-muted">Loading the log…</p>;
  if (!detail.data?.log.length) return <p className="text-xs text-fg-muted">Nothing logged yet.</p>;
  return (
    <ul className="flex flex-col gap-0.5 text-xs text-fg-muted">
      {detail.data.log.map((line, index) => (
        <li key={index}>
          {formatDate(line.created_at)} · {line.kind}
          {line.by ? ` · ${line.by.name}` : ""}
          {line.body ? ` · ${line.body}` : ""}
        </li>
      ))}
    </ul>
  );
}

function Request({ request }: { request: ReferenceRequestRow }) {
  const queryClient = useQueryClient();
  const [showLog, setShowLog] = useState(false);
  const refresh = () => {
    for (const key of ["reference-requests", "reference-pool", "reference-tally", "reference-request"]) void queryClient.invalidateQueries({ queryKey: [key] });
  };
  const failed = () => toast.error("That didn't go through. Reload and try again.");
  const choose = useMutation({ mutationFn: (poolId: string) => referenceMarketing.choose(request.id, poolId), onSuccess: refresh, onError: failed });
  const cancel = useMutation({ mutationFn: () => referenceMarketing.cancel(request.id), onSuccess: refresh, onError: failed });
  const called = useMutation({ mutationFn: () => referenceMarketing.callGiven(request.id), onSuccess: refresh, onError: failed });
  const context = [request.for_account ? `for ${request.for_account.name}` : null, request.industry, request.region, request.use_case].filter(Boolean).join(" · ");
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="text-sm">
          <div className="font-medium">{request.need}</div>
          {context ? <div className="text-xs text-fg-muted">{context}</div> : null}
          {request.chosen ? (
            <div className="text-xs text-fg-muted">
              Chosen: {request.chosen.account.name}
              {request.owner ? ` · account owner ${request.owner.name}` : ""}
            </div>
          ) : null}
          {request.decision_note ? <div className="text-xs text-fg-muted">{request.decision_note}</div> : null}
        </div>
        <Badge>{REQUEST_STATUS[request.status] ?? request.status}</Badge>
      </div>
      {request.agent_message ? <p className="text-xs text-fg-muted">{request.agent_message}</p> : null}
      {request.can_choose && request.candidates.length ? (
        <ul className="flex flex-col gap-1 rounded-md border border-line-subtle p-2">
          {request.candidates.map((candidate) => (
            <li key={candidate.pool_id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <span>
                <span className="font-medium">{candidate.account.name}</span>
                <span className="text-fg-muted"> · {candidate.why || "a match on the tags"} · used {candidate.times_used}×</span>
              </span>
              <Button size="sm" disabled={choose.isPending} onClick={() => choose.mutate(candidate.pool_id)}>
                Choose
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        {request.can_mark_call && !request.call_given_on ? (
          <Button size="sm" variant="secondary" disabled={called.isPending} onClick={() => called.mutate()}>
            Mark call given
          </Button>
        ) : null}
        {request.can_choose && ["asking_agent", "proposed", "waiting_owner"].includes(request.status) ? (
          <Button size="sm" variant="secondary" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
            Cancel request
          </Button>
        ) : null}
        <Button size="sm" variant="secondary" onClick={() => setShowLog((open) => !open)}>
          {showLog ? "Hide log" : "Show log"}
        </Button>
        {request.call_given_on ? <span className="text-xs text-fg-muted">Call given {formatDate(request.call_given_on)}</span> : null}
      </div>
      {showLog ? <Log id={request.id} /> : null}
    </li>
  );
}

/** The requests made for prospects: pick a candidate, follow the approval, mark the call given. Nothing reaches a customer until its account owner approves. */
export function RequestList({ requests }: { requests: ReferenceRequestRow[] }) {
  if (!requests.length) return <EmptyState title="No requests yet" description="Ask for a reference above: candidates appear here to choose from." />;
  return (
    <ul className="flex flex-col divide-y divide-line-subtle">
      {requests.map((request) => (
        <Request key={request.id} request={request} />
      ))}
    </ul>
  );
}

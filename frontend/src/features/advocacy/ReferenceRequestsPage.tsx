import { HeartHandshake } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { formatDate } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, EmptyState, ErrorState, Skeleton, toast } from "@/shared/ui";

import { referenceRequests, type ReferenceRequest, type ReferenceStatus } from "./referenceApi";

const STATUS: Record<string, string> = { approved: "Approved", declined: "Declined", call_given: "Call given", cancelled: "Cancelled" };
const KEY = ["reference-requests-mine"];

function context(request: ReferenceRequest): string {
  const parts = [request.for_account ? `for ${request.for_account.name}` : null, request.industry, request.region, request.use_case].filter(Boolean);
  return parts.join(" · ");
}

function Waiting({ request }: { request: ReferenceRequest }) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const done = { onSuccess: () => queryClient.invalidateQueries({ queryKey: KEY }), onError: () => toast.error("That didn't go through. Reload and try again.") };
  const approve = useMutation({ mutationFn: () => referenceRequests.approve(request.id), ...done });
  const decline = useMutation({ mutationFn: () => referenceRequests.decline(request.id, note.trim() || null), ...done });
  const busy = approve.isPending || decline.isPending;
  const customer = request.chosen?.account.name ?? "your customer";
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="text-sm">
        <span className="font-medium">{request.requested_by?.name ?? "A colleague"}</span> would like to use <span className="font-medium">{customer}</span> as a reference.
      </div>
      <p className="text-sm text-fg-muted">{request.need}</p>
      {context(request) ? <p className="text-xs text-fg-muted">{context(request)}</p> : null}
      <p className="text-xs text-fg-muted">Nothing is sent to {customer} until you approve.</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={busy || !request.can_decide} onClick={() => approve.mutate()}>
          Approve
        </Button>
        <input
          aria-label={`Why you would decline ${customer}`}
          className="h-8 min-w-0 flex-1 rounded-md border border-line bg-surface px-2 text-sm"
          placeholder="Reason, if you decline (optional)"
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
        <Button size="sm" variant="secondary" disabled={busy || !request.can_decide} onClick={() => decline.mutate()}>
          Decline
        </Button>
      </div>
    </li>
  );
}

function History({ request }: { request: ReferenceRequest }) {
  const customer = request.chosen?.account.name ?? "A customer";
  const when = request.call_given_on ?? request.decided_at;
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
      <span>
        <span className="font-medium">{customer}</span> for {request.requested_by?.name ?? "a colleague"}
        {request.decision_note ? <span className="text-fg-muted"> · {request.decision_note}</span> : null}
      </span>
      <span className="flex items-center gap-2 text-xs text-fg-muted">
        <Badge>{STATUS[request.status as ReferenceStatus] ?? request.status}</Badge>
        {when ? formatDate(when) : ""}
      </span>
    </li>
  );
}

/** The reference requests addressed to me: the ones waiting for my answer (approve or decline), and my history. The bell opens here. Nothing reaches a customer until it is approved. */
export default function ReferenceRequestsPage() {
  const requests = useQuery({ queryKey: KEY, queryFn: referenceRequests.mine });
  const all = requests.data ?? [];
  const waiting = all.filter((request) => request.status === "waiting_owner");
  const history = all.filter((request) => ["approved", "declined", "call_given"].includes(request.status));
  return (
    <section aria-label="Reference requests" className="flex flex-col gap-4 p-4 sm:p-6" data-tour="reference-requests">
      <header>
        <h1 className="flex items-center gap-2 text-lg font-semibold text-fg">
          <HeartHandshake aria-hidden className="size-5 text-fg-muted" /> Reference requests
        </h1>
        <p className="text-sm text-fg-muted">Colleagues who want to name one of your customers as a reference. You decide; nothing reaches the customer until you approve.</p>
      </header>
      {requests.isLoading ? (
        <Skeleton className="h-24" />
      ) : requests.error ? (
        <ErrorState title="Couldn't load your reference requests" />
      ) : (
        <>
          <Card>
            <CardBody>
              <h2 className="text-sm font-semibold">Waiting for you{waiting.length ? ` · ${waiting.length}` : ""}</h2>
              {waiting.length ? (
                <ul className="flex flex-col divide-y divide-line-subtle">
                  {waiting.map((request) => (
                    <Waiting key={request.id} request={request} />
                  ))}
                </ul>
              ) : (
                <EmptyState icon={HeartHandshake} title="Nothing waiting" description="When a colleague asks to use one of your customers as a reference, it shows up here and you get a bell." />
              )}
            </CardBody>
          </Card>
          {history.length ? (
            <Card>
              <CardBody>
                <h2 className="text-sm font-semibold">History</h2>
                <ul className="flex flex-col divide-y divide-line-subtle">
                  {history.map((request) => (
                    <History key={request.id} request={request} />
                  ))}
                </ul>
              </CardBody>
            </Card>
          ) : null}
        </>
      )}
    </section>
  );
}

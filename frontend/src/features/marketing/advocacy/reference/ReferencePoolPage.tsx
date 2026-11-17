import { useQuery } from "@tanstack/react-query";
import { HeartHandshake } from "lucide-react";

import { referenceMarketing } from "@/features/advocacy/referenceApi";
import { Card, CardBody, ErrorState, Skeleton } from "@/shared/ui";
import { AddToPool } from "./AddToPool";
import { PoolTable } from "./PoolTable";
import { RequestForm } from "./RequestForm";
import { RequestList } from "./RequestList";

function Tile({ label, value }: { label: string; value: number | undefined }) {
  return (
    <div className="rounded-md border border-line-subtle px-3 py-2">
      <div className="text-xs text-fg-muted">{label}</div>
      <div className="text-lg font-semibold tabular-nums">{value ?? "–"}</div>
    </div>
  );
}

/** Reference customers for Marketing: the pool and its tags, requests for a prospect, the candidates to choose from, and where each request stands. The account owner approves; nothing is sent from here. */
export default function ReferencePoolPage() {
  const tally = useQuery({ queryKey: ["reference-tally"], queryFn: referenceMarketing.tally });
  const pool = useQuery({ queryKey: ["reference-pool"], queryFn: referenceMarketing.pool });
  const requests = useQuery({ queryKey: ["reference-requests"], queryFn: referenceMarketing.requests });
  return (
    <section aria-label="Reference pool" className="flex flex-col gap-4 p-4 sm:p-6" data-tour="reference-pool">
      <header>
        <h1 className="flex items-center gap-2 text-lg font-semibold text-fg">
          <HeartHandshake aria-hidden className="size-5 text-fg-muted" /> Reference pool
        </h1>
        <p className="text-sm text-fg-muted">Customers who may be named as references. Ask for one for a prospect; the customer's account owner approves before anything reaches them.</p>
      </header>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Tile label="In the pool" value={tally.data?.pool} />
        <Tile label="Can be offered today" value={tally.data?.usable} />
        <Tile label="Open requests" value={tally.data?.requests_open} />
        <Tile label="Calls given" value={tally.data?.calls_given} />
      </div>
      <Card>
        <CardBody>
          <h2 className="text-sm font-semibold">Request a reference</h2>
          <RequestForm />
        </CardBody>
      </Card>
      <Card>
        <CardBody>
          <h2 className="text-sm font-semibold">Requests</h2>
          {requests.isLoading ? <Skeleton className="h-24" /> : requests.error ? <ErrorState title="Couldn't load the requests" /> : <RequestList requests={requests.data ?? []} />}
        </CardBody>
      </Card>
      <Card>
        <CardBody>
          <h2 className="text-sm font-semibold">The pool</h2>
          {pool.isLoading ? <Skeleton className="h-24" /> : pool.error ? <ErrorState title="Couldn't load the pool" /> : <PoolTable entries={pool.data ?? []} />}
          <AddToPool />
        </CardBody>
      </Card>
    </section>
  );
}

import { useEffect, useState } from "react";

import { useListSequences } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { useCan } from "@/shared/session/me";
import { Button, Card, CardBody, CardHeader, Select, toast } from "@/shared/ui";

import { type FollowupStarted, useFollowup, useSaveFollowup, useStartFollowup } from "./api";

const RATINGS = ["hot", "warm", "cold"] as const;

/** Follow-up by rating (E49-2): the reviewed sequence for each lead rating, and a button to start them. Marketing only. Every email still waits for a person in Review and send. */
export function FollowupCard({ eventId }: { eventId: string }) {
  const may = useCan("marketing_workspace");
  const followup = useFollowup(eventId);
  const sequences = useListSequences(undefined, { query: { enabled: may } }).data ?? [];
  const save = useSaveFollowup(eventId);
  const start = useStartFollowup(eventId);
  const [pick, setPick] = useState<Record<string, string>>({});
  const [result, setResult] = useState<FollowupStarted | null>(null);
  useEffect(() => {
    if (followup.data) setPick(Object.fromEntries(followup.data.ratings.map((r) => [r.rating, r.sequence_id])));
  }, [followup.data]);
  if (!may) return null;
  const offered = sequences.filter((s) => s.reviewed && !s.closed_to_new);
  const fail = (problem: unknown) => toast.error(isApiError(problem) ? problem.message : "That didn't work.");
  return (
    <Card data-tour="event-followup">
      <CardHeader title="Follow-up by rating" />
      <CardBody className="flex min-w-0 flex-col gap-3">
        <p className="text-sm text-fg-muted">Pick a reviewed sequence for each rating, save, then start. Nothing is sent: every email waits for a person to approve it in Review and send.</p>
        <div className="grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-3">
          {RATINGS.map((rating) => (
            <label key={rating} className="flex min-w-0 flex-col gap-1 text-xs text-fg-muted">
              {rating[0].toUpperCase() + rating.slice(1)} leads
              <Select aria-label={`${rating} follow-up sequence`} value={pick[rating] ?? ""} onChange={(e) => setPick({ ...pick, [rating]: e.target.value })}>
                <option value="">No follow-up</option>
                {offered.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </Select>
            </label>
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" disabled={save.isPending} onClick={() => save.mutate({ hot: pick.hot || null, warm: pick.warm || null, cold: pick.cold || null }, { onError: fail })}>Save</Button>
          <Button size="sm" disabled={start.isPending || !(followup.data?.ratings.length)} onClick={() => start.mutate(undefined, { onSuccess: setResult, onError: fail })}>Start follow-up</Button>
        </div>
        {result ? (
          <div role="status" className="text-sm">
            {result.ratings.map((r) => <p key={r.rating}>{`${r.rating}: ${r.enrolled + r.queued} of ${r.leads} leads enrolled.`}</p>)}
            {result.left_out.length ? <ul className="mt-1 list-disc pl-5 text-xs text-fg-muted">{result.left_out.map((l, i) => <li key={`${l.name}-${i}`}>{`${l.name}: ${l.reason}`}</li>)}</ul> : null}
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}

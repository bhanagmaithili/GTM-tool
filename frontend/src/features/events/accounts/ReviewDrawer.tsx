import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { AccountTimeline } from "@/features/accounts/AccountTimeline";
import {
  getGetEventAccountReviewQueryKey,
  getListEventAccountsQueryKey,
  matchEventAccount,
  useApproveEventAccount,
  useGetEventAccountReviewDetail,
  useIgnoreEventAccount,
  useReopenEventAccount,
} from "@/shared/api/generated/event-accounts/event-accounts";
import { useListSequences } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { Badge, Button, Dialog, Field, Select, Skeleton, Textarea, toast } from "@/shared/ui";

import { GROUP_LABEL, GROUP_TONE } from "./labels";

/**
 * One company waiting for review, in a side drawer: the real reasons (its group and the rule behind it, the flags the enrol checks use, who would start), its history
 * and its own activity timeline. An approver adds it to the event or ignores it with a reason; everyone else reads it and sees that it waits for an approver.
 */
export function ReviewDrawer({ eventId, rowId, canApprove, onClose }: { eventId: string; rowId: string; canApprove: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [sequenceId, setSequenceId] = useState("");
  const [comment, setComment] = useState("");
  const { data: sequences } = useListSequences(undefined, { query: { enabled: true } });
  const { data, isLoading, isError } = useGetEventAccountReviewDetail(eventId, rowId, sequenceId ? { sequence_id: sequenceId } : undefined);
  const approve = useApproveEventAccount();
  const ignore = useIgnoreEventAccount();
  const reopen = useReopenEventAccount();
  const offered = (sequences ?? []).filter((sequence) => sequence.reviewed && !sequence.closed_to_new);
  const done = async (message: string) => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: getListEventAccountsQueryKey(eventId) }),
      queryClient.invalidateQueries({ queryKey: getGetEventAccountReviewQueryKey(eventId) }),
    ]);
    toast.success(message);
    onClose();
  };
  const guarded = async (work: () => Promise<unknown>, message: string) => {
    try {
      await work();
      await done(message);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    }
  };
  const busy = approve.isPending || ignore.isPending || reopen.isPending;
  const state = data?.review_state;
  const text = comment.trim();
  return (
    <Dialog open onOpenChange={(next) => !next && onClose()} side="right" title={data?.name ?? "Company to review"} description="The reasons come from the CRM now: the same checks that group the list and stop a sequence start.">
      <div className="flex flex-col gap-4 overflow-y-auto px-5 pb-5" data-tour="event-review-drawer">
        {isLoading ? <Skeleton className="h-40" /> : null}
        {isError || (!isLoading && !data) ? <p className="text-sm text-danger">Couldn't load the reasons for this company.</p> : null}
        {data ? (
          <>
            <section className="flex flex-col gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={GROUP_TONE[data.group]}>{GROUP_LABEL[data.group]}</Badge>
                {state === "ignored" ? <Badge tone="danger">Ignored</Badge> : null}
              </div>
              <p className="text-sm text-fg" data-tour="event-review-rule">{data.rule}</p>
              {data.deal ? (
                <p className="text-xs text-fg-muted">
                  {data.deal.name} at {data.deal.stage.replace(/_/g, " ")}
                  {data.deal.owner ? `, ${data.deal.owner.name}` : ""}
                  {data.deal.updated_at ? `, updated ${formatDay(data.deal.updated_at)}` : ""}
                </p>
              ) : null}
              <p className="text-xs text-fg-muted">
                AE {data.ae?.name ?? "no one"}, SDR {data.sdr?.name ?? "no one"}
              </p>
            </section>
            <section className="flex flex-col gap-1" data-tour="event-review-flags">
              <h3 className="text-sm font-medium text-fg">Flags</h3>
              {data.flags.length === 0 ? <p className="text-sm text-fg-muted">Nothing flagged.</p> : null}
              <ul className="flex flex-col gap-1">
                {data.flags.map((flag) => (
                  <li key={flag.key} className="flex flex-wrap items-center gap-2 text-sm">
                    <Badge tone={flag.blocking ? "danger" : "warning"}>{flag.label}</Badge>
                    {flag.detail ? <span className="text-xs text-fg-muted">{flag.detail}</span> : null}
                  </li>
                ))}
              </ul>
              {!data.account_id && data.suggested_id ? (
                <Button
                  variant="ghost"
                  onClick={() => guarded(() => matchEventAccount(eventId, rowId, { account_id: data.suggested_id! }), "Linked")}
                >
                  Same as {data.suggested_name}? Link it
                </Button>
              ) : null}
            </section>
            <section className="flex flex-col gap-2">
              <h3 className="text-sm font-medium text-fg">People</h3>
              <p className="text-sm text-fg-muted">
                {data.people.total} in the CRM, {data.people.do_not_contact} do not contact, {data.people.unsubscribed} unsubscribed.
              </p>
              <Field label="Check who a sequence would start here" hint="Read-only: nothing is started.">
                <Select aria-label="Sequence to check" value={sequenceId} onChange={(event) => setSequenceId(event.target.value)}>
                  <option value="">No sequence</option>
                  {offered.map((sequence) => (
                    <option key={sequence.id} value={sequence.id}>
                      {sequence.name}
                    </option>
                  ))}
                </Select>
              </Field>
              {data.people.note ? <p className="text-xs text-fg-muted">{data.people.note}</p> : null}
              {data.people.will_start !== null && data.people.will_start !== undefined ? (
                <div className="text-sm text-fg" data-tour="event-review-would-start">
                  {data.people.will_start} would start, {data.people.left_out ?? 0} left out.
                  <ul className="mt-1 list-disc pl-5 text-xs text-fg-muted">
                    {Object.entries(data.people.left_out_reasons ?? {}).map(([reason, count]) => (
                      <li key={reason}>
                        {count} × {reason}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </section>
            <section className="flex flex-col gap-1">
              <h3 className="text-sm font-medium text-fg">History</h3>
              <ul className="flex flex-col gap-1 text-xs text-fg-muted">
                {data.history.map((line, index) => (
                  <li key={index}>
                    {line.state} by {line.by?.name ?? "someone"}, {formatDay(line.at)}
                    {line.comment ? `: ${line.comment}` : ""}
                  </li>
                ))}
              </ul>
            </section>
            <section className="flex flex-col gap-2" data-tour="event-review-actions">
              {!data.account_id ? <p className="text-sm text-fg-muted">Link the account first: only a company tied to a real account can join the list.</p> : null}
              {canApprove ? (
                <>
                  <Field label={state === "ignored" ? "Why re-open it (required)" : "Comment (required to ignore)"}>
                    <Textarea rows={2} value={comment} onChange={(event) => setComment(event.target.value)} />
                  </Field>
                  <div className="flex flex-wrap gap-2">
                    {state === "pending" ? (
                      <>
                        <Button variant="primary" disabled={busy || !data.can_approve_now} onClick={() => guarded(() => approve.mutateAsync({ eventId, rowId, data: { comment: text || null } }), "Added to the event")}>
                          Approve and add to event
                        </Button>
                        <Button variant="ghost" disabled={busy || !text} onClick={() => guarded(() => ignore.mutateAsync({ eventId, rowId, data: { comment: text } }), "Ignored")}>
                          Ignore
                        </Button>
                      </>
                    ) : null}
                    {state === "ignored" ? (
                      <Button variant="primary" disabled={busy || !text} onClick={() => guarded(() => reopen.mutateAsync({ eventId, rowId, data: { comment: text } }), "Back in the queue")}>
                        Re-open
                      </Button>
                    ) : null}
                  </div>
                </>
              ) : state === "pending" ? (
                <p className="text-sm text-fg-muted">Waiting for review by an approver.</p>
              ) : null}
            </section>
            {data.account_id ? (
              <section className="flex flex-col gap-1" data-tour="event-review-activity">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-medium text-fg">Recent activity</h3>
                  <Link to={`/accounts/${data.account_id}`} className="text-xs text-accent underline">
                    Open the account
                  </Link>
                </div>
                <AccountTimeline accountId={data.account_id} />
              </section>
            ) : null}
          </>
        ) : null}
      </div>
    </Dialog>
  );
}

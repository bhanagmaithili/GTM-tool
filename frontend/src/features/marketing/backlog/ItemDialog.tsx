import { useState } from "react";

import { formatDateTime } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Field, Input, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { statusOf } from "./backlog";
import { type BacklogItemDetail, useAcceptBacklogItem, useApproveBacklogItem, useBacklogItem, useChangeBacklogItem, useDeclineBacklogItem, useRejectBacklogItem, useReopenBacklogItem } from "./backlogApi";

/** One idea: where it came from, its evidence, what the owner can do with it, and its trail. Nothing is deleted: reject it with a reason instead. */
export function ItemDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const item = useBacklogItem(id);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} side="right" title={item.data?.title ?? "Idea"}>
      {item.isLoading ? <Skeleton className="h-64" /> : item.error || !item.data ? <ErrorState title="Couldn't open this idea" /> : <Body item={item.data} />}
    </Dialog>
  );
}

function Body({ item }: { item: BacklogItemDetail }) {
  const change = useChangeBacklogItem();
  const accept = useAcceptBacklogItem();
  const reject = useRejectBacklogItem();
  const reopen = useReopenBacklogItem();
  const approve = useApproveBacklogItem();
  const decline = useDeclineBacklogItem();
  const [title, setTitle] = useState(item.title);
  const [why, setWhy] = useState(item.why_now ?? "");
  const [phrase, setPhrase] = useState(item.target_phrase ?? "");
  const [audience, setAudience] = useState(item.audience ?? "");
  const [angle, setAngle] = useState(item.angle ?? "");
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const editable = item.can_manage && (item.status === "suggested" || item.status === "accepted");
  const dirty = title !== item.title || why !== (item.why_now ?? "") || phrase !== (item.target_phrase ?? "") || audience !== (item.audience ?? "") || angle !== (item.angle ?? "");

  const run = async (work: () => Promise<unknown>, done: string) => {
    try {
      await work();
      toast.success(done);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Tag color={statusOf(item.status).color}>{statusOf(item.status).label}</Tag>
        {item.awaiting_approval ? <Tag color="amber">Waiting for approval</Tag> : null}
        <span className="text-sm text-fg-muted">{item.source_label}</span>
      </div>
      {item.reject_reason ? <p className="text-sm">Rejected: {item.reject_reason}</p> : null}
      {editable ? (
        <form
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() => change.mutateAsync({ id: item.id, data: { title: title.trim(), why_now: why.trim() || null, target_phrase: phrase.trim() || null, audience: audience.trim() || null, angle: angle.trim() || null } }), "Saved");
          }}
        >
          <Field label="Title">
            <Input value={title} onChange={(event) => setTitle(event.target.value)} />
          </Field>
          <Field label="Why now">
            <Textarea value={why} onChange={(event) => setWhy(event.target.value)} rows={2} />
          </Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Target phrase">
              <Input value={phrase} onChange={(event) => setPhrase(event.target.value)} />
            </Field>
            <Field label="Audience">
              <Input value={audience} onChange={(event) => setAudience(event.target.value)} />
            </Field>
          </div>
          <Field label="Angle">
            <Input value={angle} onChange={(event) => setAngle(event.target.value)} />
          </Field>
          <Button type="submit" size="sm" className="self-start" disabled={!dirty || title.trim().length < 3} loading={change.isPending}>
            Save changes
          </Button>
        </form>
      ) : (
        <dl className="flex flex-col gap-2 text-sm">
          {item.why_now ? <div><dt className="text-fg-muted">Why now</dt><dd>{item.why_now}</dd></div> : null}
          {item.target_phrase ? <div><dt className="text-fg-muted">Target phrase</dt><dd>{item.target_phrase}</dd></div> : null}
          {item.audience ? <div><dt className="text-fg-muted">Audience</dt><dd>{item.audience}</dd></div> : null}
          {item.angle ? <div><dt className="text-fg-muted">Angle</dt><dd>{item.angle}</dd></div> : null}
        </dl>
      )}
      {item.evidence.length ? (
        <div className="flex flex-col gap-1 text-sm">
          <span className="font-medium">Evidence</span>
          <ul className="flex flex-col gap-1">
            {item.evidence.map((e, index) => (
              <li key={index} className="break-words">
                {e.source ? <span className="text-fg-muted">{e.source}: </span> : null}
                {e.ref && /^https?:\/\//.test(e.ref) ? (
                  <a href={e.ref} target="_blank" rel="noreferrer" className="underline">
                    {e.excerpt || e.ref}
                  </a>
                ) : (
                  (e.excerpt ?? e.ref)
                )}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {item.awaiting_approval ? (
        <div className="flex flex-col gap-2 rounded-md border border-line-subtle p-3">
          <p className="text-sm">{item.can_approve ? "The owner accepted this suggestion. Approve it to make it the next theme, or decline it with a reason." : "The owner accepted this suggestion. It is waiting for the approval step."}</p>
          {item.can_approve ? (
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="primary" loading={approve.isPending} onClick={() => void run(() => approve.mutateAsync(item.id), "Approved")}>
                  Approve
                </Button>
                <Button size="sm" onClick={() => setRejecting((on) => !on)}>
                  Decline
                </Button>
              </div>
              {rejecting ? (
                <div className="flex flex-col gap-2">
                  <Field label="Why decline it? (kept, so the same idea isn't suggested again)">
                    <Textarea value={reason} onChange={(event) => setReason(event.target.value)} rows={2} />
                  </Field>
                  <Button size="sm" className="self-start" disabled={reason.trim().length < 3} loading={decline.isPending} onClick={() => void run(() => decline.mutateAsync({ id: item.id, reason: reason.trim() }), "Declined")}>
                    Decline with this reason
                  </Button>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
      {item.can_manage && !item.awaiting_approval ? (
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap gap-2">
            {item.status === "suggested" ? (
              <Button size="sm" variant="primary" loading={accept.isPending} onClick={() => void run(() => accept.mutateAsync(item.id), "Accepted")}>
                Accept
              </Button>
            ) : null}
            {item.status === "suggested" || item.status === "accepted" ? (
              <Button size="sm" onClick={() => setRejecting((on) => !on)}>
                Reject
              </Button>
            ) : null}
            {item.status === "rejected" ? (
              <Button size="sm" loading={reopen.isPending} onClick={() => void run(() => reopen.mutateAsync(item.id), "Back in Suggested")}>
                Reopen
              </Button>
            ) : null}
          </div>
          {rejecting ? (
            <div className="flex flex-col gap-2">
              <Field label="Why reject it? (kept, so the same idea isn't suggested again)">
                <Textarea value={reason} onChange={(event) => setReason(event.target.value)} rows={2} />
              </Field>
              <Button size="sm" className="self-start" disabled={reason.trim().length < 3} loading={reject.isPending} onClick={() => void run(() => reject.mutateAsync({ id: item.id, reason: reason.trim() }), "Rejected")}>
                Reject with this reason
              </Button>
            </div>
          ) : null}
        </div>
      ) : item.can_manage || item.awaiting_approval ? null : (
        <p className="text-sm text-fg-muted">The channel's owner decides on this idea.</p>
      )}
      <div className="flex flex-col gap-1 text-sm">
        <span className="font-medium">Trail</span>
        <ul className="flex flex-col gap-1 text-fg-muted">
          {item.events.map((e, index) => (
            <li key={index}>
              {formatDateTime(e.created_at)} · {e.by?.name ?? "The agent"} · {e.kind}
              {e.body ? `: ${e.body}` : ""}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

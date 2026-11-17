import { Check, ChevronUp, Undo2, X } from "lucide-react";
import { useState } from "react";

import { Button, Field, Input, Tag, Textarea, toast } from "@/shared/ui";
import { STATUS } from "./backlog";
import { type BacklogItem, useAcceptBacklogItem, useChangeBacklogItem, useReopenBacklogItem, useRejectBacklogItem } from "./backlogApi";
import { useMoveUpBacklogItem } from "./ideaApi";

export type CardMode = "review" | "next" | "used";

async function attempt(work: () => Promise<unknown>, done: string) {
  try {
    await work();
    toast.success(done);
  } catch (error) {
    toast.error(error instanceof Error ? error.message : "That wasn't saved");
  }
}

/** One idea: title, angle, the query it targets, evidence links. Accept / Edit / Reject only for people who can act on the channel (owner, head, admin); everyone else reads. Nothing is deleted: a rejection keeps its reason. */
export function IdeaCard({ item, mode, canAct, first, onOpen }: { item: BacklogItem; mode: CardMode; canAct: boolean; first?: boolean; onOpen: () => void }) {
  const accept = useAcceptBacklogItem();
  const reject = useRejectBacklogItem();
  const reopen = useReopenBacklogItem();
  const change = useChangeBacklogItem();
  const moveUp = useMoveUpBacklogItem();
  const [editing, setEditing] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [title, setTitle] = useState(item.title);
  const [angle, setAngle] = useState(item.angle ?? "");
  const [phrase, setPhrase] = useState(item.target_phrase ?? "");
  const allowed = canAct && item.can_manage;
  const decide = allowed && mode === "review" && !item.awaiting_approval;
  const links = item.evidence.filter((e) => e.ref && /^https?:\/\//.test(e.ref));
  const dirty = title !== item.title || angle !== (item.angle ?? "") || phrase !== (item.target_phrase ?? "");

  return (
    <article className="flex flex-col gap-2 rounded-lg border border-line-subtle bg-surface p-4" aria-label={item.title}>
      <div className="flex flex-wrap items-center gap-2">
        {first ? <Tag color="green">Feeds the next run</Tag> : null}
        {item.status === "scheduled" ? <Tag color={STATUS.scheduled.color}>{STATUS.scheduled.label}</Tag> : null}
        {mode === "used" ? <Tag color={STATUS[item.status].color}>{STATUS[item.status].label}</Tag> : null}
        {item.awaiting_approval ? <Tag color="amber">Waiting for approval</Tag> : null}
        <span className="text-sm text-fg-muted">{item.source_label}</span>
      </div>
      {editing ? (
        <form
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            void attempt(async () => {
              await change.mutateAsync({ id: item.id, data: { title: title.trim(), angle: angle.trim() || null, target_phrase: phrase.trim() || null } });
              setEditing(false);
            }, "Saved");
          }}
        >
          <Field label="Title">
            <Input value={title} onChange={(event) => setTitle(event.target.value)} />
          </Field>
          <Field label="Angle">
            <Textarea value={angle} onChange={(event) => setAngle(event.target.value)} rows={2} />
          </Field>
          <Field label="Target query">
            <Input value={phrase} onChange={(event) => setPhrase(event.target.value)} />
          </Field>
          <div className="flex gap-2">
            <Button type="submit" size="sm" variant="primary" disabled={!dirty || title.trim().length < 3} loading={change.isPending}>
              Save
            </Button>
            <Button type="button" size="sm" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <>
          <h3 className="min-w-0 break-words font-medium">{item.title}</h3>
          {item.angle ? <p className="text-sm break-words">{item.angle}</p> : item.why_now ? <p className="text-sm break-words">{item.why_now}</p> : null}
          {mode === "used" && item.reject_reason ? <p className="text-sm break-words text-fg-muted">Rejected: {item.reject_reason}</p> : null}
          <div className="flex flex-wrap items-center gap-2 text-sm">
            {item.target_phrase ? <Tag color="blue">{item.target_phrase}</Tag> : null}
            {links.map((e, index) => (
              <a key={index} href={e.ref ?? undefined} target="_blank" rel="noreferrer" className="max-w-full truncate rounded-md border border-line-subtle px-2 py-0.5 underline">
                {e.source || e.excerpt || "Evidence"}
              </a>
            ))}
          </div>
        </>
      )}
      {rejecting ? (
        <div className="flex flex-col gap-2">
          <Field label="Why reject it? (kept, so the same idea isn't suggested again)">
            <Textarea value={reason} onChange={(event) => setReason(event.target.value)} rows={2} />
          </Field>
          <div className="flex gap-2">
            <Button size="sm" disabled={reason.trim().length < 3} loading={reject.isPending} onClick={() => void attempt(async () => { await reject.mutateAsync({ id: item.id, reason: reason.trim() }); setRejecting(false); }, "Rejected")}>
              Reject with this reason
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setRejecting(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {decide && !editing && !rejecting ? (
          <>
            <Button size="sm" variant="primary" loading={accept.isPending} onClick={() => void attempt(() => accept.mutateAsync(item.id), "Accepted")}>
              <Check /> Accept
            </Button>
            <Button size="sm" onClick={() => setEditing(true)}>
              Edit
            </Button>
            <Button size="sm" onClick={() => setRejecting(true)}>
              <X /> Reject
            </Button>
          </>
        ) : null}
        {allowed && mode === "next" && item.status === "accepted" && !editing && !rejecting ? (
          <>
            {!first ? (
              <Button size="sm" loading={moveUp.isPending} onClick={() => void attempt(() => moveUp.mutateAsync(item.id), "Moved up")}>
                <ChevronUp /> Move up
              </Button>
            ) : null}
            <Button size="sm" onClick={() => setEditing(true)}>
              Edit
            </Button>
            <Button size="sm" loading={reopen.isPending} onClick={() => void attempt(() => reopen.mutateAsync(item.id), "Back in To review")}>
              <Undo2 /> Back to review
            </Button>
            <Button size="sm" onClick={() => setRejecting(true)}>
              <X /> Reject
            </Button>
          </>
        ) : null}
        {allowed && mode === "used" && item.status === "rejected" ? (
          <Button size="sm" loading={reopen.isPending} onClick={() => void attempt(() => reopen.mutateAsync(item.id), "Back in To review")}>
            <Undo2 /> Back to review
          </Button>
        ) : null}
        <Button size="sm" variant="ghost" onClick={onOpen}>
          Details
        </Button>
      </div>
    </article>
  );
}

import { useState } from "react";

import { useGetOpenFeedback } from "@/shared/api/generated/feedback/feedback";
import type { FeedbackItem, FeedbackMoveAction, FeedbackSummary } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Select, Textarea } from "@/shared/ui";
import type { Board } from "./useBoard";

function DoneDialog({ item, board, onClose }: { item: FeedbackItem; board: Board; onClose: () => void }) {
  const [whatChanged, setWhatChanged] = useState(item.what_changed ?? "");
  const [where, setWhere] = useState(item.where_to_check ?? "");
  const done = () => board.move.mutate({ feedbackId: item.id, data: { action: "mark_done", what_changed: whatChanged.trim(), where_to_check: where.trim() || null } }, { onSuccess: onClose });
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Mark as done"
      description="Whoever raised this gets an email now."
      footer={
        <Button variant="primary" disabled={!whatChanged.trim() || board.busy} onClick={done}>
          Mark as done
        </Button>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="What changed" hint="In words for whoever raised it. The email carries this.">
          <Textarea rows={3} maxLength={2000} className="min-h-16" value={whatChanged} placeholder="The filter now stays when you come back from a deal." onChange={(event) => setWhatChanged(event.target.value)} />
        </Field>
        <Field label="Where to see it" hint="Optional. A page like /deals makes the email's link go there.">
          <Input maxLength={500} value={where} placeholder="/deals" onChange={(event) => setWhere(event.target.value)} />
        </Field>
      </div>
    </Dialog>
  );
}

function DuplicateDialog({ item, board, onClose }: { item: FeedbackItem; board: Board; onClose: () => void }) {
  const [of, setOf] = useState("");
  const options = useGetOpenFeedback({ leave_out: item.id });
  const fold = () => board.duplicate.mutate({ feedbackId: item.id, data: { of } }, { onSuccess: onClose });
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="Mark as a duplicate"
      description="It folds under the task you pick. Whoever raised this is told when that one goes live, and you can undo it from Ignored and duplicates."
      footer={
        <Button variant="primary" disabled={!of || board.busy} onClick={fold}>
          Mark as a duplicate
        </Button>
      }
    >
      <Field label="Same as">
        <Select value={of} onChange={(event) => setOf(event.target.value)}>
          <option value="">Pick a task</option>
          {(options.data ?? []).map((option) => (
            <option key={option.id} value={option.id}>
              {option.heading}
            </option>
          ))}
        </Select>
      </Field>
    </Dialog>
  );
}

/** What this person can do with this task right now. Everything's also refused on the server, so this only hides what wouldn't work. */
export function TaskActions({ item, access, board }: { item: FeedbackItem; access: FeedbackSummary; board: Board }) {
  const [folding, setFolding] = useState(false);
  const [closing, setClosing] = useState(false);
  if (!access.can_review) return null;
  const act = (action: FeedbackMoveAction, label: string, variant: "primary" | "secondary" | "ghost" = "secondary") => (
    <Button key={action} size="sm" variant={variant} disabled={board.busy} onClick={() => board.move.mutate({ feedbackId: item.id, data: { action } })}>
      {label}
    </Button>
  );
  const fold = (
    <Button key="duplicate" size="sm" variant="ghost" disabled={board.busy} onClick={() => setFolding(true)}>
      Duplicate
    </Button>
  );
  const ignore = act("ignore", "Ignore", "ghost");
  const markDone = (variant: "primary" | "secondary" = "secondary") => (
    <Button key="mark_done" size="sm" variant={variant} disabled={board.busy} onClick={() => setClosing(true)}>
      Mark as done
    </Button>
  );
  const buttons = {
    review: [act("fix_on_priority", "Fix on priority", "primary"), act("add_to_roadmap", "Add to roadmap"), fold, ignore],
    roadmap: [access.can_approve ? act("approve", "Approve for development", "primary") : act("ask_approval", "Ask for approval", "primary"), fold, ignore],
    waiting_approval: access.can_approve ? [act("approve", "Approve", "primary"), act("send_back", "Send back")] : [],
    ready: [markDone(), ...(access.can_approve ? [act("send_back", "Send back")] : [])],
    building: [markDone(), ...(access.can_approve ? [act("send_back", "Stop and send back")] : [])],
    built: [markDone("primary")],
    live: [act("restore", "Reopen")],
    ignored: [act("restore", "Restore")],
    duplicate: [act("restore", "Not a duplicate")],
  }[item.stage];
  if (!buttons.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {buttons}
      {folding ? <DuplicateDialog item={item} board={board} onClose={() => setFolding(false)} /> : null}
      {closing ? <DoneDialog item={item} board={board} onClose={() => setClosing(false)} /> : null}
    </div>
  );
}

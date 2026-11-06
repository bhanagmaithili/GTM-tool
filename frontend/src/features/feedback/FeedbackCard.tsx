import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { getGetFeedbackAudioUrl } from "@/shared/api/generated/feedback/feedback";
import type { FeedbackEditCategory, FeedbackItem, FeedbackSummary } from "@/shared/api/generated/model";
import { apiBlob } from "@/shared/api/http";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Button, Card, CardBody, Field, Input, Select, Tag, Textarea, toast } from "@/shared/ui";
import { CATEGORIES, canEdit, STAGE } from "./statuses";
import { TaskActions } from "./TaskActions";
import { AttachmentStrip } from "./AttachmentStrip";
import { TaskActivity } from "./TaskActivity";
import { useBoard } from "./useBoard";

function Playback({ feedbackId }: { feedbackId: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  if (url) return <audio controls autoPlay src={url} aria-label="Voice note" className="h-9 w-full max-w-96" />;
  return (
    <Button
      size="sm"
      disabled={loading}
      onClick={async () => {
        setLoading(true);
        try {
          setUrl(URL.createObjectURL(await apiBlob(getGetFeedbackAudioUrl(feedbackId))));
        } catch {
          toast.error("The voice note didn't load");
        } finally {
          setLoading(false);
        }
      }}
    >
      Play the voice note
    </Button>
  );
}

function Words({ item }: { item: FeedbackItem }) {
  return (
    <>
      {item.text ? <p className="whitespace-pre-wrap break-words text-fg">{item.text}</p> : null}
      {item.has_audio ? (
        <div className="flex flex-col items-start gap-1.5">
          <Playback feedbackId={item.id} />
          {item.transcript ? <p className="whitespace-pre-wrap break-words text-fg">{item.transcript}</p> : null}
          {item.transcript_status === "pending" ? <p className="text-xs text-fg-muted">Being written out. This takes a minute or two.</p> : null}
          {item.transcript_status === "failed" ? <p className="text-xs text-fg-muted">{item.transcript_error} You can still play it.</p> : null}
        </div>
      ) : null}
    </>
  );
}

/** Saved when you leave the box, and only if it changed. */
function useDraft(saved: string | null | undefined): [string, (value: string) => void] {
  const [draft, setDraft] = useState(saved ?? "");
  useEffect(() => setDraft(saved ?? ""), [saved]);
  return [draft, setDraft];
}

function Fields({ item, board }: { item: FeedbackItem; board: ReturnType<typeof useBoard> }) {
  const [title, setTitle] = useDraft(item.title);
  const [solution, setSolution] = useDraft(item.proposed_solution);
  const save = (data: { title?: string; category?: FeedbackEditCategory; proposed_solution?: string }) => board.edit.mutate({ feedbackId: item.id, data });
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-col gap-2 sm:flex-row">
        <Field label="Title" className="min-w-0 flex-1">
          <Input maxLength={200} value={title} placeholder={item.heading} onChange={(event) => setTitle(event.target.value)} onBlur={() => title.trim() !== (item.title ?? "") && save({ title: title.trim() })} />
        </Field>
        <Field label="Category" className="sm:w-44">
          <Select value={item.category ?? ""} onChange={(event) => save({ category: (event.target.value || null) as FeedbackEditCategory })}>
            <option value="">Not set</option>
            {CATEGORIES.map((category) => (
              <option key={category.value} value={category.value}>
                {category.label}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label="Proposed solution">
        <Textarea rows={3} maxLength={5000} className="min-h-16" value={solution} placeholder="What should be done about this" onChange={(event) => setSolution(event.target.value)} onBlur={() => solution.trim() !== (item.proposed_solution ?? "") && save({ proposed_solution: solution.trim() })} />
      </Field>
    </div>
  );
}

function Labelled({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs font-medium text-fg-muted">{label}</span>
      <div className="whitespace-pre-wrap break-words text-fg">{children}</div>
    </div>
  );
}

function clock(due: string, now: Date): { text: string; late: boolean } {
  const hours = Math.round((new Date(due).getTime() - now.getTime()) / 3_600_000);
  if (hours < 0) return { text: `${-hours} ${hours === -1 ? "hour" : "hours"} late`, late: true };
  return { text: hours === 0 ? "Due within the hour" : `Due in ${hours} ${hours === 1 ? "hour" : "hours"}`, late: false };
}

function Progress({ item, now }: { item: FeedbackItem; now: Date }) {
  const due = item.due_at && !["built", "live"].includes(item.stage) ? clock(item.due_at, now) : null;
  return (
    <>
      {item.approved_solution ? <Labelled label="Approved solution">{item.approved_solution}</Labelled> : null}
      {item.approved_by && item.approved_at ? (
        <p className="flex flex-wrap items-center gap-1.5 text-xs text-fg-subtle">
          Approved by {item.approved_by}, {formatRelative(item.approved_at, now)}
          {due ? <Tag color={due.late ? "red" : "amber"}>{due.text}</Tag> : null}
        </p>
      ) : null}
      {item.blocked_question ? <Labelled label="Stopped to ask">{item.blocked_question}</Labelled> : null}
      {item.what_changed ? <Labelled label="What changed">{item.what_changed}</Labelled> : null}
      {item.where_to_check ? <Labelled label="Where to see it">{item.where_to_check}</Labelled> : null}
      {item.branch ? (
        <p className="break-words text-xs text-fg-subtle">
          {item.branch}
          {item.commit_sha ? ` · ${item.commit_sha.slice(0, 8)}` : ""}
        </p>
      ) : null}
    </>
  );
}

/** The AI's guess at a duplicate. Nothing folds until a reviewer says so. */
function Suggestion({ item, access, board }: { item: FeedbackItem; access: FeedbackSummary; board: ReturnType<typeof useBoard> }) {
  const main = item.suggested_duplicate_of;
  if (!main) return null;
  return (
    <div className="flex flex-col gap-2 rounded-md bg-surface-raised p-3">
      <p className="break-words text-sm text-fg">
        <span className="font-medium">The AI thinks this is the same as:</span> {main.heading}
      </p>
      {item.suggested_duplicate_reason ? <p className="break-words text-xs text-fg-muted">{item.suggested_duplicate_reason}</p> : null}
      {access.can_review ? (
        <div className="flex flex-wrap gap-1.5">
          <Button size="sm" disabled={board.busy} onClick={() => board.duplicate.mutate({ feedbackId: item.id, data: { of: main.id } })}>
            Yes, it's a duplicate
          </Button>
          <Button size="sm" variant="ghost" disabled={board.busy} onClick={() => board.dismiss.mutate({ feedbackId: item.id })}>
            No, keep it separate
          </Button>
        </div>
      ) : null}
    </div>
  );
}

function AiNote({ item, access, board, now }: { item: FeedbackItem; access: FeedbackSummary; board: ReturnType<typeof useBoard>; now: Date }) {
  const canAsk = access.can_review && access.ai_read_on && canEdit(item.stage);
  if (!item.ai_read_at && !canAsk) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-subtle">
      {item.ai_read_at ? <span>The AI read this {formatRelative(item.ai_read_at, now)}. Anything it filled in is a suggestion.</span> : <span>The AI hasn't read this yet.</span>}
      {canAsk && item.ai_read_at ? (
        <Button size="xs" variant="ghost" disabled={board.busy} onClick={() => board.readAgain.mutate({ feedbackId: item.id })}>
          Read again
        </Button>
      ) : null}
    </div>
  );
}

/** One task: what they said and where they were, the solution, and what can be done with it. */
export function FeedbackCard({ item, access, now }: { item: FeedbackItem; access: FeedbackSummary; now: Date }) {
  const board = useBoard();
  const samePage = item.page.startsWith("/") && !item.page.startsWith("//");
  const editable = access.can_review && canEdit(item.stage);
  const category = CATEGORIES.find((option) => option.value === item.category);
  return (
    <Card>
      <CardBody className="flex flex-col gap-3">
        <div className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h3 className="min-w-0 break-words font-medium text-fg">{item.heading}</h3>
            {category ? <Tag color={category.color}>{category.label}</Tag> : null}
            {item.stage !== "review" ? <Tag color={STAGE[item.stage].color}>{STAGE[item.stage].label}</Tag> : null}
          </div>
          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-fg-muted">
            <span className="text-fg">{item.sender ?? "Someone who's left"}</span>
            {item.viewing_as ? <Tag>Viewing as {item.viewing_as}</Tag> : null}
            <span title={formatDateTime(item.created_at)}>{formatRelative(item.created_at, now)}</span>
            <span className="text-fg-subtle">on</span>
            {samePage ? (
              <Link to={item.page} className="min-w-0 truncate underline underline-offset-2 hover:text-fg">
                {item.page}
              </Link>
            ) : (
              <span className="min-w-0 truncate">{item.page}</span>
            )}
          </div>
          {item.also_raised_by.length ? <p className="text-xs text-fg-muted">Also raised by {item.also_raised_by.join(", ")}</p> : null}
          {item.duplicate_of ? <p className="break-words text-xs text-fg-muted">Same as: {item.duplicate_of.heading}</p> : null}
        </div>
        <Words item={item} />
        <AttachmentStrip feedbackId={item.id} files={item.attachments} />
        <Suggestion item={item} access={access} board={board} />
        {editable ? <Fields item={item} board={board} /> : item.proposed_solution && !item.approved_solution ? <Labelled label="Proposed solution">{item.proposed_solution}</Labelled> : null}
        {canEdit(item.stage) ? <AiNote item={item} access={access} board={board} now={now} /> : null}
        <Progress item={item} now={now} />
        <TaskActions item={item} access={access} board={board} />
        <TaskActivity item={item} access={access} now={now} />
      </CardBody>
    </Card>
  );
}

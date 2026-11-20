import { Check, Trash2, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { fromLocalInput, toLocalInput } from "@/features/calls/callRules";
import type { TouchChannel } from "@/features/sequences/LogTouchDialog";
import { StepActionButton } from "@/features/sequences/StepActionButton";
import { useGetTask } from "@/shared/api/generated/tasks/tasks";
import type { TaskItem, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Avatar, Button, Dialog, ErrorState, Field, InlineEdit, Input, Kbd, Select, Skeleton, Tag, Textarea } from "@/shared/ui";
import { recordHref, SNOOZES, snoozeTo } from "./taskDue";
import { useRefreshTasks, type TaskActions } from "./useTaskActions";

interface Props {
  taskId: string;
  team: TeamMember[] | undefined;
  actions: TaskActions;
  onClose: () => void;
  onCall: (task: TaskItem) => void;
  onTouch: (channel: TouchChannel, task: TaskItem, initial?: string) => void;
  morningHour?: number;
  /** Optional, default nothing: the one slot for Marketing's blocks (Choose-the-theme, Decide), drawn under the status row. Sales, Partners and the Tasks page do not pass it. */
  extraBlocks?: (task: TaskItem) => ReactNode;
  /** Optional, default the stored text: the Details text to show (Marketing hides internal strings; the record keeps them). */
  detailsText?: (task: TaskItem) => string | null;
  /** Optional, default the stored title: the words to show in the header (Marketing shows the row's words, so the two match; the record keeps the title). */
  titleText?: (task: TaskItem) => string | null;
}

/** Everything about one task, editable in place, with its conversation. */
export function TaskDetailSheet({ taskId, team, actions, onClose, onCall, onTouch, morningHour = 9, extraBlocks, detailsText, titleText }: Props) {
  const now = useNow();
  const refresh = useRefreshTasks();
  const detail = useGetTask(taskId);
  const [comment, setComment] = useState("");
  const [description, setDescription] = useState<string | null>(null);
  const t = detail.data;

  const send = async () => {
    if (!comment.trim() || !t) return;
    if (await actions.comment(t.id, comment.trim())) setComment("");
  };

  return (
    <Dialog
      open
      side="right"
      className="w-[min(36rem,100vw)]"
      onOpenChange={(open) => !open && onClose()}
      title={t ? <InlineEdit label="Task" value={(titleText ? titleText(t) : null) ?? t.title} readOnly={!t.can_manage} onSave={(value) => (value && value.trim().length >= 3 ? actions.update(t.id, { title: value.trim() }) : Promise.reject(new Error("Say what needs doing")))} /> : "Task"}
      footer={
        t ? (
          <>
            {t.can_delete ? (
              <Button variant="ghost" className="mr-auto text-danger" onClick={() => window.confirm(`Delete "${t.title}"?`) && void actions.remove(t.id).then((ok) => ok && onClose())}>
                <Trash2 /> Delete
              </Button>
            ) : null}
            {t.status === "open" && t.can_manage && t.kind !== "sequence" ? (
              <>
                <Button onClick={() => void actions.dismiss(t.id).then((ok) => ok && onClose())}>
                  <X /> Dismiss
                </Button>
                <Button variant="primary" onClick={() => void actions.complete(t.id).then((ok) => ok && onClose())}>
                  <Check /> Mark done
                </Button>
              </>
            ) : t.status !== "open" && t.can_manage && t.kind !== "sequence" ? (
              <Button onClick={() => void actions.reopen(t.id)}>Reopen</Button>
            ) : null}
          </>
        ) : null
      }
    >
      {!t && detail.error ? (
        // A 4xx isn't retried, so without this a link to a deleted task would load forever.
        <ErrorState
          title={isApiError(detail.error) && detail.error.status === 404 ? "This task is gone" : "The task didn't load"}
          description={isApiError(detail.error) ? detail.error.message : undefined}
          action={<Button onClick={() => void detail.refetch()}>Try again</Button>}
        />
      ) : !t ? (
        <Skeleton className="h-48" />
      ) : (
        <div className="flex flex-col gap-5 text-sm">
          <div className="flex flex-wrap items-center gap-1.5">
            <Tag color={t.status === "open" ? "blue" : t.status === "needs_approval" ? "amber" : "green"}>{t.status === "open" ? "Open" : t.status === "needs_approval" ? "Needs approval" : t.status === "completed" ? "Done" : "Dismissed"}</Tag>
            {t.kind === "sequence" && t.step ? <Tag color="blue">{t.step.sequence_name} · step {t.step.number}/{t.step.total}</Tag> : null}
            {t.kind === "suggested" ? <Tag color="purple">Suggested by the CRM</Tag> : null}
            <span className="text-xs text-fg-muted">
              Added {formatRelative(t.created_at, now)}
              {t.created_by ? ` by ${t.created_by.name}` : ""}
            </span>
          </div>

          {extraBlocks?.(t)}

          {t.record ? (
            <Link to={recordHref(t.record)} className="flex items-center gap-2.5 rounded-lg border border-line p-2.5 hover:border-fg-subtle">
              <Avatar name={t.record.name} shape={t.record.type === "contact" ? "circle" : "square"} />
              <span className="min-w-0">
                <span className="block truncate font-medium text-fg">{t.record.name}</span>
                {t.record.subtitle ? <span className="block truncate text-xs text-fg-muted">{t.record.subtitle}</span> : null}
              </span>
            </Link>
          ) : null}

          {t.status === "open" && t.kind === "sequence" && t.step ? (
            <div className="flex flex-wrap items-center gap-2 rounded-lg bg-surface-raised p-2.5">
              <span className="flex-1 text-fg-muted">
                {t.step.type === "email" ? "Sending the email" : t.step.type === "task" ? "Marking it done" : "Logging the touch"} completes this step and schedules the
                next one.
              </span>
              <StepActionButton step={t.step} taskId={t.id} prospectId={t.prospect?.id} onCall={() => onCall(t)} onTouch={(channel, _id, initial) => onTouch(channel, t, initial)} onChanged={() => refresh(t.id)} />
            </div>
          ) : null}

          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Due">
              <Input
                type="datetime-local"
                disabled={!t.can_manage || t.status !== "open"}
                defaultValue={t.due_at ? toLocalInput(new Date(t.due_at)) : ""}
                key={t.due_at ?? "none"}
                onBlur={(event) => {
                  const next = fromLocalInput(event.target.value);
                  if (next !== (t.due_at ? new Date(t.due_at).toISOString() : null)) void actions.reschedule(t.id, next ? new Date(next) : null, t.due_at);
                }}
              />
            </Field>
            <Field label="Assigned to">
              <Select disabled={!t.can_manage} value={t.assignee?.id ?? ""} onChange={(event) => void actions.update(t.id, { assigned_to_id: event.target.value || null }, "Reassigned")}>
                <option value="">Unassigned</option>
                {team?.map((person) => (
                  <option key={person.id} value={person.id}>
                    {person.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          {t.status === "open" && t.can_manage ? (
            <div className="-mt-3 flex flex-wrap gap-1.5">
              {SNOOZES.map((snooze) => (
                <button key={snooze.key} type="button" onClick={() => void actions.reschedule(t.id, snoozeTo(snooze.key, now, morningHour), t.due_at)} className="h-6 rounded-full border border-line px-2 text-xs text-fg-muted hover:text-fg">
                  {snooze.label}
                </button>
              ))}
            </div>
          ) : null}
          <Field label="Priority">
            <Select disabled={!t.can_manage} value={t.priority ?? "medium"} onChange={(event) => void actions.update(t.id, { priority: event.target.value as "low" | "medium" | "high" })}>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </Select>
          </Field>
          <Field label="Details">
            <Textarea
              rows={3}
              readOnly={!t.can_manage}
              value={description ?? (detailsText ? detailsText(t) : t.description) ?? ""}
              placeholder={t.can_manage ? "Add context for whoever picks this up" : "No details"}
              onChange={(event) => setDescription(event.target.value)}
              onBlur={() => description !== null && description !== ((detailsText ? detailsText(t) : t.description) ?? "") && void actions.update(t.id, { description: description.trim() || null })}
            />
          </Field>

          <section className="flex flex-col gap-2">
            <h3 className="text-xs font-medium text-fg-muted">Notes and updates</h3>
            {"comments" in t && t.comments.length ? (
              <ul className="flex flex-col gap-2">
                {t.comments.map((c) => (
                  <li key={c.id} className="flex gap-2">
                    <Avatar name={c.author?.name ?? null} size="sm" />
                    <div className="min-w-0">
                      <div className="text-xs text-fg-muted">
                        <span className="font-medium text-fg">{c.author?.name ?? "Someone"}</span> · {formatRelative(c.at, now)}
                      </div>
                      <p className="whitespace-pre-wrap text-fg">{c.body}</p>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-fg-subtle">Nothing yet. Note the outcome or hand over context here.</p>
            )}
            {t.can_manage ? (
              <div className="flex flex-col gap-1.5">
                <Textarea
                  rows={2}
                  value={comment}
                  onChange={(event) => setComment(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                      event.preventDefault();
                      void send();
                    }
                  }}
                  placeholder="What happened, what's next…"
                />
                <div className="flex items-center justify-end gap-2">
                  <span className="text-xs text-fg-subtle max-sm:hidden">
                    <Kbd>⌘</Kbd> <Kbd>Enter</Kbd>
                  </span>
                  <Button size="sm" disabled={!comment.trim()} onClick={() => void send()}>
                    Add note
                  </Button>
                </div>
              </div>
            ) : null}
          </section>
        </div>
      )}
    </Dialog>
  );
}

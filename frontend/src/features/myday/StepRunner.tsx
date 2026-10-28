import { ArrowLeft, ArrowRight, Check, SkipForward } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { StepActionButton } from "@/features/sequences/StepActionButton";
import { useRefreshTasks, type TaskActions } from "@/features/tasks/useTaskActions";
import type { TaskWork } from "@/features/tasks/useTaskWork";
import type { TaskItem } from "@/shared/api/generated/model";
import { Button, Dialog, EmptyState, Kbd, Tag } from "@/shared/ui";

const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));

interface Props {
  /** The sequence steps due now, as My day lists them. */
  due: TaskItem[];
  work: TaskWork;
  actions: TaskActions;
  onClose: () => void;
}

/**
 * Work mode: the due sequence steps one at a time, call, LinkedIn, WhatsApp, task or email to check, each with its
 * one action. A step that's done (or skipped) moves on to the next; the arrow keys move between them.
 */
export function StepRunner({ due, work, actions, onClose }: Props) {
  const refresh = useRefreshTasks();
  // The order and the steps as they were when work mode opened, so finished ones can still say "done".
  const [order] = useState(() => due.map((task) => task.id));
  const [seen] = useState(() => new Map(due.map((task) => [task.id, task])));
  const [index, setIndex] = useState(0);
  const dueKey = due.map((task) => task.id).join(",");
  const open = new Set(dueKey.split(","));
  const id = order[index];
  const task = due.find((t) => t.id === id) ?? seen.get(id);
  const done = Boolean(id) && !open.has(id);
  const left = order.filter((taskId) => open.has(taskId)).length;

  const go = useCallback((by: -1 | 1) => setIndex((current) => Math.min(order.length - 1, Math.max(0, current + by))), [order.length]);

  // A step that's done moves on to the next one still due, after a moment to see it went through.
  useEffect(() => {
    if (!done) return;
    const still = new Set(dueKey.split(","));
    const next = order.findIndex((taskId, i) => i > index && still.has(taskId));
    if (next < 0) return;
    const timer = window.setTimeout(() => setIndex(next), 700);
    return () => window.clearTimeout(timer);
  }, [done, dueKey, index, order]);

  // ← and → move between steps, unless you're typing or another window (a call, an email) is open on top.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (typing(event.target) || document.querySelectorAll('[role="dialog"]').length > 1) return;
      if (event.key === "ArrowRight") go(1);
      else if (event.key === "ArrowLeft") go(-1);
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  return (
    <Dialog
      open
      onOpenChange={(next) => !next && onClose()}
      side="right"
      title="Work through your steps"
      description={left ? `${left} of ${order.length} still to do.` : "All done."}
      footer={
        <div className="flex w-full items-center justify-between gap-2">
          <Button variant="ghost" disabled={index === 0} onClick={() => go(-1)}>
            <ArrowLeft /> Previous
          </Button>
          <span className="hidden items-center gap-1 text-xs text-fg-subtle sm:inline-flex">
            <Kbd>←</Kbd> <Kbd>→</Kbd> to move
          </span>
          <Button disabled={index >= order.length - 1} onClick={() => go(1)}>
            Next <ArrowRight />
          </Button>
        </div>
      }
    >
      {!task ? (
        <EmptyState title="Nothing due" description="Sequence steps show up here when they come due." />
      ) : (
        <div className="flex flex-col gap-4 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-fg-muted">
            <span className="tabular-nums">
              {index + 1} of {order.length}
            </span>
            {task.step ? (
              <Tag color="blue">
                {task.step.sequence_name} · step {task.step.number}/{task.step.total}
              </Tag>
            ) : null}
          </div>
          <div>
            <p className="text-base font-semibold text-fg">{task.prospect?.name ?? task.record?.name ?? "Someone"}</p>
            {task.record?.subtitle ? <p className="text-fg-muted">{task.record.subtitle}</p> : null}
          </div>
          <div className="rounded-lg border border-line px-3 py-2.5">
            <p className="font-medium text-fg">{task.title}</p>
            {task.description ? <p className="mt-1 whitespace-pre-wrap text-fg-muted">{task.description}</p> : null}
          </div>
          {done ? (
            <p role="status" className="flex items-center gap-2 text-success">
              <Check aria-hidden className="size-4" /> Done.{left ? " On to the next one…" : " That was the last one."}
            </p>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              {task.step && task.prospect ? (
                <StepActionButton
                  step={task.step}
                  taskId={task.id}
                  prospectId={task.prospect.id}
                  onCall={() => work.callTask(task)}
                  onTouch={(channel, _id, initial) => work.touchTask(channel, task, initial)}
                  onChanged={() => refresh(task.id)}
                  size="md"
                />
              ) : null}
              <Button onClick={() => void actions.dismiss(task.id)}>
                <SkipForward /> Skip this step
              </Button>
              {task.prospect ? (
                <Button asChild variant="ghost">
                  <Link to={`/prospects/${task.prospect.id}?tab=outreach`}>Their page</Link>
                </Button>
              ) : null}
            </div>
          )}
        </div>
      )}
    </Dialog>
  );
}

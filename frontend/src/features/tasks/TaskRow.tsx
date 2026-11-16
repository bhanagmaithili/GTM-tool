import { AlarmClock, Building2, CalendarDays, Check, Handshake, MessageSquare, RotateCcw, Send, Sparkles, User } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import type { MouseEvent } from "react";
import { Link } from "react-router-dom";

import { getListMarketingSignalsQueryKey, getMarketingSignalStatsQueryKey, useMarkMarketingSignalActed } from "@/shared/api/generated/intent/intent";
import { StepActionButton } from "@/features/sequences/StepActionButton";
import type { TouchChannel } from "@/features/sequences/LogTouchDialog";
import type { TaskItem } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDateTime } from "@/shared/lib/format";
import { Avatar, Button, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger, Tag, Tooltip } from "@/shared/ui";
import { DoIt } from "./DoIt";
import { actionHref, bucketOf, CAMPAIGN_ACTIONS, dueLabel, recordHref, SNOOZES, snoozeTo } from "./taskDue";
import { useRefreshTasks, type TaskActions } from "./useTaskActions";

const RECORD_ICON = { contact: User, deal: Handshake, company: Building2, sequence: Send, event: CalendarDays } as const;

interface Props {
  task: TaskItem;
  now: Date;
  actions: TaskActions;
  onOpen: (task: TaskItem) => void;
  onCall: (task: TaskItem) => void;
  onTouch: (channel: TouchChannel, task: TaskItem, initial?: string) => void;
  selection?: { selected: boolean; onChange: (selected: boolean) => void };
  showRecord?: boolean;
  showAssignee?: boolean;
  morningHour?: number;
}

/** One task: what it is, what it's about, when it's due, and the action that clears it. */
export function TaskRow({ task, now, actions, onOpen, onCall, onTouch, selection, showRecord = true, showAssignee = true, morningHour = 9 }: Props) {
  const refresh = useRefreshTasks();
  const queryClient = useQueryClient();
  const markActed = useMarkMarketingSignalActed();
  const open = task.status === "open";
  const bucket = bucketOf(task.due_at, now);
  const late = open && bucket === "overdue";
  const place = actionHref(task.recommended_action);
  const Icon = task.record ? RECORD_ICON[task.record.type] : null;
  const due = open ? dueLabel(task.due_at, now) : task.completed_at ? `Done ${new Date(task.completed_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}` : "Closed";
  const dueTone = late ? "font-medium text-danger" : bucket === "today" && open ? "text-warning" : "text-fg-muted";
  const openRow = (event: MouseEvent<HTMLElement>) => {
    if (!(event.target as HTMLElement).closest("a, button, input, [role=menu]")) onOpen(task);
  };

  return (
    <li onClick={openRow} className={cn("group/row flex cursor-pointer items-start gap-3 px-3 py-2.5 hover:bg-surface-raised", !open && "opacity-70")}>
      {selection ? (
        <input
          type="checkbox"
          aria-label={`Select ${task.title}`}
          checked={selection.selected}
          onChange={(event) => selection.onChange(event.target.checked)}
          className="mt-1 size-3.5 shrink-0 accent-accent"
        />
      ) : null}
      {task.kind === "sequence" && open ? (
        <span aria-hidden className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full bg-tag-blue-bg text-[10px] font-semibold text-tag-blue-fg">
          {task.step?.number ?? "•"}
        </span>
      ) : task.kind === "sequence" ? (
        // A closed step stays closed: its sequence has moved on, and reopening the task wouldn't move it back.
        <span aria-hidden className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border border-success bg-success text-white">
          <Check className="size-3" />
        </span>
      ) : (
        <button
          type="button"
          disabled={!task.can_manage}
          aria-label={open ? `Mark "${task.title}" done` : `Reopen "${task.title}"`}
          title={task.can_manage ? undefined : "Only the assignee, whoever created it, or an admin can change this task"}
          onClick={() => void (open ? actions.complete(task.id) : actions.reopen(task.id))}
          className={cn(
            "mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border transition-colors disabled:cursor-not-allowed",
            open ? "border-fg-subtle hover:border-success hover:bg-success-soft" : "border-success bg-success text-white",
          )}
        >
          {open ? <Check className="size-3 opacity-0 group-hover/row:opacity-60" /> : <Check className="size-3" />}
        </button>
      )}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <button type="button" onClick={() => onOpen(task)} className={cn("text-left text-sm text-fg hover:underline", open ? "font-medium" : "line-through")}>
            {task.title}
          </button>
          {task.kind === "sequence" && task.step ? (
            <Tag color="blue">
              {task.step.sequence_name} · step {task.step.number}/{task.step.total}
            </Tag>
          ) : null}
          {task.kind === "suggested" ? (
            <Tag color="purple">
              <Sparkles className="size-3" /> Suggested
            </Tag>
          ) : null}
          {task.reply_signal_id ? <Tag color="blue">Reply</Tag> : null}
          {task.priority === "high" && open ? <Tag color="red">High</Tag> : null}
        </div>
        <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-fg-muted">
          {/* On a phone the due date sits here, leaving the row's width to the title. */}
          <span className={cn("tabular-nums sm:hidden", dueTone)}>{due}</span>
          {showRecord && task.record && Icon ? (
            <Link to={recordHref(task.record)} className="inline-flex min-w-0 items-center gap-1 hover:text-fg hover:underline">
              <Icon aria-hidden className="size-3 shrink-0" />
              <span className="truncate">{task.record.name}</span>
              {task.record.subtitle ? <span className="truncate text-fg-subtle">· {task.record.subtitle}</span> : null}
            </Link>
          ) : null}
          {task.program ? <Tag>{task.channel ? `${task.program} · ${task.channel}` : task.program}</Tag> : null}
          {task.comment_count ? (
            <span className="inline-flex items-center gap-0.5">
              <MessageSquare aria-hidden className="size-3" /> {task.comment_count}
            </span>
          ) : null}
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {open && task.kind === "sequence" && task.step ? (
          <StepActionButton step={task.step} taskId={task.id} prospectId={task.prospect?.id} onCall={() => onCall(task)} onTouch={(channel, _id, initial) => onTouch(channel, task, initial)} onChanged={() => refresh(task.id)} />
        ) : null}
        {open && (place || (task.kind === "suggested" && task.recommended_action && CAMPAIGN_ACTIONS.has(task.recommended_action))) ? (
          <Button size="sm" asChild>
            <Link to={place ?? "/review-send"}>Open Review & send</Link>
          </Button>
        ) : null}
        {open && task.reply_signal_id && task.can_manage ? (
          <Button
            size="sm"
            variant="secondary"
            disabled={markActed.isPending}
            onClick={() =>
              void markActed.mutateAsync({ signalId: task.reply_signal_id as string }).then(() => {
                refresh(task.id);
                for (const key of [getListMarketingSignalsQueryKey(), getMarketingSignalStatsQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
              })
            }
          >
            Acted on
          </Button>
        ) : null}
        {open && task.kind === "suggested" && task.recommended_action && !CAMPAIGN_ACTIONS.has(task.recommended_action) && task.can_manage ? (
          <DoIt action={task.recommended_action} onAccept={() => void actions.accept(task.id)} />
        ) : null}
        <Tooltip content={task.due_at ? formatDateTime(task.due_at) : "No due date"}>
          <span className={cn("w-28 text-right text-xs whitespace-nowrap tabular-nums max-sm:hidden", dueTone)}>{due}</span>
        </Tooltip>
        {showAssignee ? (
          <Tooltip content={task.assignee ? task.assignee.name : "Unassigned"}>
            <span>
              <Avatar name={task.assignee?.name ?? null} size="sm" />
            </span>
          </Tooltip>
        ) : null}
        {open && task.can_manage ? (
          <Menu>
            <MenuTrigger asChild>
              <Button size="icon" variant="ghost" aria-label={`Snooze "${task.title}"`} className="opacity-60 group-hover/row:opacity-100">
                <AlarmClock />
              </Button>
            </MenuTrigger>
            <MenuContent>
              <MenuLabel>Snooze until</MenuLabel>
              {SNOOZES.map((snooze) => (
                <MenuItem key={snooze.key} onSelect={() => void actions.reschedule(task.id, snoozeTo(snooze.key, now, morningHour), task.due_at)}>
                  {snooze.label}
                </MenuItem>
              ))}
            </MenuContent>
          </Menu>
        ) : !open && task.can_manage && task.kind !== "sequence" ? (
          <Button size="icon" variant="ghost" aria-label={`Reopen "${task.title}"`} onClick={() => void actions.reopen(task.id)}>
            <RotateCcw />
          </Button>
        ) : (
          <span className="w-7" />
        )}
      </div>
    </li>
  );
}

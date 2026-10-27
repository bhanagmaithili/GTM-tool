import { useQueryClient } from "@tanstack/react-query";
import { Check, Plus, RotateCcw, Trash2, X } from "lucide-react";
import { useState } from "react";

import { getListRecordTasksQueryKey, useListRecordTasks } from "@/shared/api/generated/tasks/tasks";
import type { ListRecordTasksEntityType, RecordTask, TeamMember } from "@/shared/api/generated/model";
import { createTask, deleteTask, setTaskStatus } from "@/shared/api/legacyWork";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { cn } from "@/shared/lib/cn";
import { useNow } from "@/shared/lib/useNow";
import { Button, EmptyState, Input, Select, Skeleton, Tag, toast, type TagColor } from "@/shared/ui";

const KIND: Record<RecordTask["kind"], { label: string; color: TagColor }> = {
  manual: { label: "Task", color: "gray" },
  sequence: { label: "Sequence step", color: "blue" },
  system: { label: "Suggested", color: "purple" },
};

interface Props {
  entityType: ListRecordTasksEntityType;
  entityId: string;
  team: TeamMember[] | undefined;
  meId: string | undefined;
  canEdit: boolean;
}

/** The record's to-dos: what's due, who has it, and a quick way to add one. */
export function RecordTasks({ entityType, entityId, team, meId, canEdit }: Props) {
  const now = useNow();
  const queryClient = useQueryClient();
  const tasks = useListRecordTasks({ entity_type: entityType, entity_id: entityId });
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");
  const [assignee, setAssignee] = useState<string | null>(meId ?? null);
  const [priority, setPriority] = useState<"low" | "medium" | "high">("medium");
  const [busy, setBusy] = useState<string | null>(null);
  const refresh = () => void queryClient.invalidateQueries({ queryKey: getListRecordTasksQueryKey({ entity_type: entityType, entity_id: entityId }) });

  const run = async (key: string, action: () => Promise<unknown>, done: string) => {
    setBusy(key);
    try {
      await action();
      toast.success(done);
      refresh();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
    } finally {
      setBusy(null);
    }
  };

  const add = () =>
    run(
      "add",
      () =>
        createTask({
          entity_type: entityType,
          entity_id: entityId,
          title: title.trim(),
          priority,
          ...(due ? { due_at: new Date(due).toISOString() } : {}),
          ...(assignee ? { assigned_to_id: assignee } : {}),
        }).then(() => {
          setTitle("");
          setDue("");
        }),
      "Task added",
    );

  const rows = tasks.data ?? [];
  const open = rows.filter((task) => task.status === "open");
  const closed = rows.filter((task) => task.status !== "open");
  return (
    <div className="flex flex-col gap-4">
      {canEdit ? (
        <form
          className="flex flex-wrap items-end gap-2 rounded-lg border border-line p-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (title.trim()) void add();
          }}
        >
          <Input aria-label="New task" value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Add a task: send the deck, book the demo…" className="min-w-56 flex-1" />
          <Input aria-label="Due" type="datetime-local" value={due} onChange={(event) => setDue(event.target.value)} className="w-auto" />
          <Select aria-label="Priority" value={priority} onChange={(event) => setPriority(event.target.value as typeof priority)} className="w-auto">
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </Select>
          <Select aria-label="Assignee" value={assignee ?? ""} onChange={(event) => setAssignee(event.target.value || null)} className="w-auto max-w-44">
            <option value="">Unassigned</option>
            {team?.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
              </option>
            ))}
          </Select>
          <Button type="submit" size="sm" variant="primary" disabled={!title.trim()} loading={busy === "add"}>
            <Plus /> Add
          </Button>
        </form>
      ) : null}
      {tasks.isLoading ? (
        <Skeleton className="h-24" />
      ) : !rows.length ? (
        <EmptyState title="No tasks yet" description="Tasks you add, sequence steps and the CRM's suggestions for this record show up here." />
      ) : (
        <ul className="divide-y divide-line-subtle rounded-lg border border-line">
          {[...open, ...closed].map((task) => {
            const done = task.status !== "open";
            const late = !done && task.due_at && new Date(task.due_at) < now;
            return (
              <li key={task.id} className="flex items-start gap-3 px-3 py-2.5">
                {canEdit ? (
                  <button
                    type="button"
                    aria-label={done ? `Reopen ${task.title}` : `Mark ${task.title} done`}
                    disabled={busy === task.id}
                    onClick={() => void run(task.id, () => setTaskStatus(task.id, done ? "open" : "completed"), done ? "Task reopened" : "Task done")}
                    className={cn("mt-0.5 grid size-4 shrink-0 place-items-center rounded border", done ? "border-success bg-success text-white" : "border-fg-subtle hover:border-fg")}
                  >
                    {done ? <Check className="size-3" /> : null}
                  </button>
                ) : null}
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5 text-sm">
                    <span className={done ? "text-fg-muted line-through" : "font-medium text-fg"}>{task.title}</span>
                    <Tag color={KIND[task.kind].color}>{KIND[task.kind].label}</Tag>
                    {task.priority === "high" ? <Tag color="red">High</Tag> : null}
                  </div>
                  <p className="text-xs text-fg-muted">
                    {done ? (
                      `${task.status === "dismissed" ? "Dismissed" : "Done"}${task.completed_at ? ` ${formatRelative(task.completed_at, now)}` : ""}`
                    ) : task.due_at ? (
                      <span className={late ? "text-danger" : undefined} title={formatDateTime(task.due_at)}>
                        Due {formatRelative(task.due_at, now)}
                      </span>
                    ) : (
                      "No due date"
                    )}
                    {task.assignee ? ` · ${task.assignee.name}` : " · Unassigned"}
                  </p>
                </div>
                {canEdit && !done ? (
                  <Button size="icon" variant="ghost" aria-label={`Dismiss ${task.title}`} onClick={() => void run(task.id, () => setTaskStatus(task.id, "dismissed"), "Task dismissed")}>
                    <X />
                  </Button>
                ) : null}
                {canEdit && done ? (
                  <Button size="icon" variant="ghost" aria-label={`Reopen ${task.title}`} onClick={() => void run(task.id, () => setTaskStatus(task.id, "open"), "Task reopened")}>
                    <RotateCcw />
                  </Button>
                ) : null}
                {canEdit && task.kind === "manual" ? (
                  <Button size="icon" variant="ghost" aria-label={`Delete ${task.title}`} onClick={() => window.confirm(`Delete "${task.title}"?`) && void run(task.id, () => deleteTask(task.id), "Task deleted")}>
                    <Trash2 />
                  </Button>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

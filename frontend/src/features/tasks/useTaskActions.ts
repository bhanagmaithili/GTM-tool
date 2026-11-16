import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { getGetMyDayCountQueryKey, getGetMyDayQueryKey } from "@/shared/api/generated/my-day/my-day";
import { getGetTaskQueryKey, getGetTaskQueueQueryKey, getListRecordTasksQueryKey } from "@/shared/api/generated/tasks/tasks";
import { acceptTask, addTaskComment, deleteTask, setTaskStatus, updateTask, type TaskChange } from "@/shared/api/legacyWork";
import { toast } from "@/shared/ui";

/** Refresh every view of tasks: the queue, the badge, record panels, My day and an open task. */
export function useRefreshTasks() {
  const queryClient = useQueryClient();
  return useCallback(
    (taskId?: string) => {
      for (const key of [getGetTaskQueueQueryKey(), getListRecordTasksQueryKey(), getGetMyDayQueryKey(), getGetMyDayCountQueryKey()]) {
        void queryClient.invalidateQueries({ queryKey: key });
      }
      if (taskId) void queryClient.invalidateQueries({ queryKey: getGetTaskQueryKey(taskId) });
    },
    [queryClient],
  );
}

/** Every change a person makes to a task, with the confirmation and the refresh. */
export function useTaskActions() {
  const refresh = useRefreshTasks();

  const run = useCallback(
    async (taskId: string, action: () => Promise<unknown>, done: string, undo?: () => Promise<unknown>) => {
      try {
        await action();
        refresh(taskId);
        // Long enough to notice a slip and take it back.
        toast.success(done, undo ? { duration: 8000, action: { label: "Undo", onClick: () => void undo().then(() => refresh(taskId)) } } : undefined);
        return true;
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "That didn't work");
        return false;
      }
    },
    [refresh],
  );

  return {
    complete: (id: string) => run(id, () => setTaskStatus(id, "completed"), "Done", () => setTaskStatus(id, "open")),
    reopen: (id: string) => run(id, () => setTaskStatus(id, "open"), "Reopened"),
    dismiss: (id: string) => run(id, () => setTaskStatus(id, "dismissed"), "Dismissed", () => setTaskStatus(id, "open")),
    /** Skipping a sequence step moves its sequence on, which reopening the task can't take back, so there's no undo. */
    skip: (id: string) => run(id, () => setTaskStatus(id, "dismissed"), "Step skipped"),
    reschedule: (id: string, due: Date | null, previous?: string | null) =>
      run(
        id,
        () => updateTask(id, { due_at: due ? due.toISOString() : null }),
        due ? `Moved to ${due.toLocaleString("en-US", { weekday: "short", hour: "numeric", minute: "2-digit", hour12: true })}` : "Due date cleared",
        previous === undefined ? undefined : () => updateTask(id, { due_at: previous }),
      ),
    update: (id: string, change: TaskChange, done = "Saved") => run(id, () => updateTask(id, change), done),
    comment: (id: string, body: string) => run(id, () => addTaskComment(id, body), "Note added"),
    accept: (id: string) => run(id, () => acceptTask(id), "Done: the CRM made the change"),
    remove: (id: string) => run(id, () => deleteTask(id), "Task deleted"),
  };
}

export type TaskActions = ReturnType<typeof useTaskActions>;

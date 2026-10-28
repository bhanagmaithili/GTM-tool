import { Plus } from "lucide-react";
import { useState } from "react";

import { useListRecordTasks } from "@/shared/api/generated/tasks/tasks";
import type { ListRecordTasksEntityType, TeamMember } from "@/shared/api/generated/model";
import { createTask } from "@/shared/api/legacyWork";
import { useNow } from "@/shared/lib/useNow";
import { usePreference } from "@/shared/session/preferences";
import { Button, EmptyState, ErrorState, Input, Skeleton, toast } from "@/shared/ui";
import { NewTaskDialog } from "./NewTaskDialog";
import { TaskDetailSheet } from "./TaskDetailSheet";
import { snoozeTo } from "./taskDue";
import { TaskRow } from "./TaskRow";
import { TaskWork } from "./TaskWork";
import { useRefreshTasks, useTaskActions } from "./useTaskActions";
import { useTaskWork } from "./useTaskWork";

interface Props {
  entityType: ListRecordTasksEntityType;
  entityId: string;
  name: string;
  team: TeamMember[] | undefined;
  meId: string | undefined;
  canEdit: boolean;
}

/** The record's to-dos: type one and press Enter (yours, due tomorrow morning), or add the details. */
export function RecordTasks({ entityType, entityId, name, team, meId, canEdit }: Props) {
  const now = useNow();
  const refresh = useRefreshTasks();
  const actions = useTaskActions();
  const work = useTaskWork();
  const [morningHour] = usePreference("tasks.morning_hour", 9);
  const tasks = useListRecordTasks({ entity_type: entityType, entity_id: entityId });
  const [title, setTitle] = useState("");
  const [adding, setAdding] = useState(false);
  const [detailed, setDetailed] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);

  const quickAdd = async () => {
    if (title.trim().length < 3) return;
    setAdding(true);
    try {
      await createTask({ entity_type: entityType, entity_id: entityId, title: title.trim(), due_at: snoozeTo("tomorrow", new Date(), morningHour).toISOString() });
      setTitle("");
      refresh();
      toast.success("Task added for tomorrow morning", { description: "Open it to change the time or who it's for." });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The task wasn't added");
    } finally {
      setAdding(false);
    }
  };

  const rows = tasks.data ?? [];
  return (
    <div className="flex flex-col gap-4">
      {canEdit ? (
        <form
          className="flex gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void quickAdd();
          }}
        >
          <Input aria-label="New task" value={title} onChange={(event) => setTitle(event.target.value)} placeholder={`Add a task for ${name}, e.g. send the case study`} className="flex-1" />
          <Button type="submit" size="sm" variant="primary" disabled={title.trim().length < 3} loading={adding}>
            <Plus /> Add
          </Button>
          <Button type="button" size="sm" onClick={() => setDetailed(true)}>
            Details…
          </Button>
        </form>
      ) : null}
      {tasks.isLoading ? (
        <Skeleton className="h-24" />
      ) : tasks.error ? (
        <ErrorState title="Tasks didn't load" action={<Button onClick={() => void tasks.refetch()}>Retry</Button>} />
      ) : !rows.length ? (
        <EmptyState title="No tasks yet" description="Tasks you add, sequence steps and the CRM's suggestions for this record show up here." />
      ) : (
        <ul className="divide-y divide-line-subtle rounded-lg border border-line">
          {rows.map((task) => (
            <TaskRow key={task.id} task={task} now={now} actions={actions} morningHour={morningHour} showRecord={false} onOpen={(t) => setOpenId(t.id)} onCall={work.callTask} onTouch={work.touchTask} />
          ))}
        </ul>
      )}
      {detailed ? <NewTaskDialog team={team} meId={meId} morningHour={morningHour} record={{ type: entityType, id: entityId, name }} onClose={() => setDetailed(false)} /> : null}
      {openId ? <TaskDetailSheet taskId={openId} team={team} actions={actions} onClose={() => setOpenId(null)} onCall={work.callTask} onTouch={work.touchTask} morningHour={morningHour} /> : null}
      <TaskWork work={work} />
    </div>
  );
}

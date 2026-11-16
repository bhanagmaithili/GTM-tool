import { useState } from "react";

import { useApproveMarketingTask, useGetTaskQueue, useSendMarketingTaskBack } from "@/shared/api/generated/tasks/tasks";
import type { TaskItem } from "@/shared/api/generated/model";
import { Button, Card, Tag, Textarea, toast } from "@/shared/ui";
import { useRefreshTasks } from "./useTaskActions";

const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;

function Waiting({ task, mine, onOpen }: { task: TaskItem; mine: boolean; onOpen: (id: string) => void }) {
  const refresh = useRefreshTasks();
  const approve = useApproveMarketingTask();
  const sendBack = useSendMarketingTaskBack();
  const [reason, setReason] = useState<string | null>(null);
  const act = async (run: () => Promise<unknown>, done: string) => {
    try {
      await run();
      toast.success(done);
      refresh(task.id);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
    }
  };
  return (
    <li className="flex flex-col gap-2 px-3 py-2.5">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <button type="button" onClick={() => onOpen(task.id)} className="text-left text-sm font-medium hover:underline">
          {task.title}
        </button>
        <Tag color="amber">Needs approval</Tag>
        {task.program ? <Tag color="gray">{task.channel ? `${task.program} · ${task.channel}` : task.program}</Tag> : null}
      </div>
      <p className="text-xs text-fg-muted">
        {mine ? `Waiting for ${task.approver?.name ?? "its approver"}` : `${task.assignee?.name ?? "Someone"} says it is done`}
        {task.done_when ? ` · Done when: ${task.done_when}` : ""}
      </p>
      {!mine && reason === null ? (
        <div className="flex gap-2">
          <Button size="sm" variant="primary" disabled={approve.isPending} onClick={() => void act(() => approve.mutateAsync({ taskId: task.id }), "Approved")}>
            Approve
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setReason("")}>
            Send back
          </Button>
        </div>
      ) : null}
      {!mine && reason !== null ? (
        <div className="flex flex-col gap-2">
          <Textarea aria-label="What needs changing" value={reason} onChange={(event) => setReason(event.target.value)} placeholder="What needs changing?" rows={2} />
          <div className="flex gap-2">
            <Button size="sm" variant="primary" disabled={!reason.trim() || sendBack.isPending} onClick={() => void act(() => sendBack.mutateAsync({ taskId: task.id, data: { note: reason.trim() } }), "Sent back")}>
              Send back
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setReason(null)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
    </li>
  );
}

/** Marketing's tasks that are done and waiting on an approver: yours to approve or send back, and your own that are waiting. Nothing shows when nothing is waiting. */
export function ApprovalPanel({ onOpen }: { onOpen: (id: string) => void }) {
  const approving = useGetTaskQueue({ scope: "approving", status: "needs_approval", tz: TZ }, { query: { staleTime: 30_000 } }).data?.items ?? [];
  const waiting = useGetTaskQueue({ scope: "mine", status: "needs_approval", tz: TZ }, { query: { staleTime: 30_000 } }).data?.items ?? [];
  const mineOnly = waiting.filter((task) => !approving.some((a) => a.id === task.id));
  if (!approving.length && !mineOnly.length) return null;
  return (
    <div className="flex flex-col gap-3 border-b border-line px-4 py-3 md:px-6">
      {approving.length ? (
        <Card>
          <h2 className="border-b border-line-subtle px-3 py-2 text-sm font-medium">Waiting for your approval · {approving.length}</h2>
          <ul className="divide-y divide-line-subtle">{approving.map((task) => <Waiting key={task.id} task={task} mine={false} onOpen={onOpen} />)}</ul>
        </Card>
      ) : null}
      {mineOnly.length ? (
        <Card>
          <h2 className="border-b border-line-subtle px-3 py-2 text-sm font-medium">Waiting for someone to approve · {mineOnly.length}</h2>
          <ul className="divide-y divide-line-subtle">{mineOnly.map((task) => <Waiting key={task.id} task={task} mine onOpen={onOpen} />)}</ul>
        </Card>
      ) : null}
    </div>
  );
}

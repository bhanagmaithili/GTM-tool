import type { TouchChannel } from "@/features/sequences/LogTouchDialog";
import { TaskRow } from "@/features/tasks/TaskRow";
import type { TaskActions } from "@/features/tasks/useTaskActions";
import type { FollowUp, TaskItem } from "@/shared/api/generated/model";
import { EmptyState, Stagger } from "@/shared/ui";
import type { DayItem } from "./dayItems";
import { FollowUpRow } from "./FollowUpRow";
import { useFirstFew } from "./useFirstFew";

const FIRST = 10;

interface Props {
  items: DayItem[];
  now: Date;
  morningHour: number;
  canAct: boolean;
  actions: TaskActions;
  onOpenTask: (task: TaskItem) => void;
  onCallTask: (task: TaskItem) => void;
  onTouchTask: (channel: TouchChannel, task: TaskItem, initial?: string) => void;
  onCallFollowUp: (followup: FollowUp) => void;
  onTouchFollowUp: (followup: FollowUp, channel: TouchChannel) => void;
  onMoveFollowUp: (followup: FollowUp, at: Date | null) => void;
}

export function DoNow({ items, now, morningHour, canAct, actions, onOpenTask, onCallTask, onTouchTask, onCallFollowUp, onTouchFollowUp, onMoveFollowUp }: Props) {
  const { shown, more } = useFirstFew(items, FIRST);
  if (!items.length) {
    return <EmptyState title="Nothing due right now" description="Callbacks, sequence steps and tasks show up here when they come due." />;
  }
  return (
    <>
      <Stagger as="ul" className="divide-y divide-line-subtle rounded-lg border border-line">
        {shown.map((item) =>
          item.kind === "followup" ? (
            <FollowUpRow
              key={`f:${item.followup.prospect.id}`}
              item={item.followup}
              now={now}
              morningHour={morningHour}
              canAct={canAct}
              onCall={() => onCallFollowUp(item.followup)}
              onTouch={(channel) => onTouchFollowUp(item.followup, channel)}
              onMove={(at) => onMoveFollowUp(item.followup, at)}
            />
          ) : (
            <TaskRow key={`t:${item.task.id}`} task={item.task} now={now} actions={actions} morningHour={morningHour} showAssignee={false} onOpen={onOpenTask} onCall={onCallTask} onTouch={onTouchTask} />
          ),
        )}
      </Stagger>
      {more}
    </>
  );
}

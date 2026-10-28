import { useState } from "react";

import type { CallTarget } from "@/features/calls/CallScreen";
import type { TouchChannel, TouchProspect } from "@/features/sequences/LogTouchDialog";
import type { TaskItem } from "@/shared/api/generated/model";

export interface PendingTouch {
  channel: TouchChannel;
  prospect: TouchProspect;
  taskId?: string;
  initial?: string;
}

/** Calling or logging a touch from a task: a sequence step's task completes when the touch is logged. */
export function useTaskWork() {
  const [call, setCall] = useState<CallTarget | null>(null);
  const [touch, setTouch] = useState<PendingTouch | null>(null);
  const stepId = (task: TaskItem) => (task.kind === "sequence" && task.status === "open" ? task.id : undefined);
  return {
    call,
    touch,
    callTask: (task: TaskItem) => {
      if (task.prospect) setCall({ prospectId: task.prospect.id, phone: task.prospect.phone, cadenceTaskId: stepId(task), dialOnOpen: true });
    },
    touchTask: (channel: TouchChannel, task: TaskItem, initial?: string) => {
      if (task.prospect) setTouch({ channel, prospect: task.prospect, taskId: stepId(task), initial });
    },
    setCall,
    setTouch,
  };
}

export type TaskWork = ReturnType<typeof useTaskWork>;

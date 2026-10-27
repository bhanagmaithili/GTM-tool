import type { FollowUp, TaskItem } from "@/shared/api/generated/model";

export type DayItem = { kind: "followup"; due: string; followup: FollowUp } | { kind: "task"; due: string; task: TaskItem };

/** Follow-ups, sequence steps and tasks due by tonight, in one list, the most overdue first. */
export function mergeDay(followups: FollowUp[], tasks: TaskItem[]): DayItem[] {
  return [
    ...followups.map((followup): DayItem => ({ kind: "followup", due: followup.due_at, followup })),
    ...tasks.map((task): DayItem => ({ kind: "task", due: task.due_at ?? "", task })),
  ].sort((a, b) => new Date(a.due).getTime() - new Date(b.due).getTime());
}

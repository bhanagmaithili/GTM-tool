import type { FollowUp, TaskItem } from "@/shared/api/generated/model";

export type DayItem = { kind: "followup"; due: string; followup: FollowUp } | { kind: "task"; due: string; task: TaskItem };

// The migration's "Follow up personally" tasks all carry the day it ran, so by date they'd sit above what's really due.
const backlog = (item: DayItem) => item.kind === "task" && item.task.recommended_action === "follow_up_personally";

/** Follow-ups, sequence steps and tasks due by tonight, in one list, the most overdue first, the migration's follow-ups after the rest. */
export function mergeDay(followups: FollowUp[], tasks: TaskItem[]): DayItem[] {
  return [
    ...followups.map((followup): DayItem => ({ kind: "followup", due: followup.due_at, followup })),
    ...tasks.map((task): DayItem => ({ kind: "task", due: task.due_at ?? "", task })),
  ].sort((a, b) => Number(backlog(a)) - Number(backlog(b)) || new Date(a.due).getTime() - new Date(b.due).getTime());
}

/** The Monday of `now`'s week, as YYYY-MM-DD in local time: the prompt comes back each week until the dates are right. */
export function weekOf(now: Date): string {
  const monday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - ((now.getDay() + 6) % 7));
  return `${monday.getFullYear()}-${String(monday.getMonth() + 1).padStart(2, "0")}-${String(monday.getDate()).padStart(2, "0")}`;
}

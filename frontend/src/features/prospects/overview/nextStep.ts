export type NowAction =
  | { kind: "call"; label: "Call" | "Call again" | "Call: follow-up due" }
  | { kind: "step"; taskId: string; channel: string }
  | { kind: "review" }
  | { kind: "sequence" }
  | { kind: "comment" }
  | null;

export interface NowInput {
  dnc: boolean;
  canCall: boolean;
  canEdit: boolean;
  isOwner: boolean;
  reviewer: boolean;
  hasPhone: boolean;
  pendingReview: boolean;
  /** Due today or overdue. */
  followupDue: boolean;
  /** A manual step of the current enrolment that's due. */
  dueStep?: { taskId: string; channel: string };
  inSequence: boolean;
  canEnroll: boolean;
  calls: number;
}

/** The one main button on "Where it stands". Never more than one, and none for someone who mustn't be contacted. */
export function primaryAction(i: NowInput): NowAction {
  if (i.dnc) return null;
  if (i.pendingReview && i.reviewer) return { kind: "review" };
  if (i.followupDue && i.hasPhone && i.canCall) return { kind: "call", label: "Call: follow-up due" };
  if (i.dueStep) return { kind: "step", taskId: i.dueStep.taskId, channel: i.dueStep.channel };
  if (i.hasPhone && i.canCall && i.calls === 0) return { kind: "call", label: "Call" };
  if (i.isOwner && !i.inSequence && i.canEnroll && !i.pendingReview) return { kind: "sequence" };
  if (i.hasPhone && i.canCall) return { kind: "call", label: "Call again" };
  if (i.canEdit) return { kind: "comment" };
  return null;
}

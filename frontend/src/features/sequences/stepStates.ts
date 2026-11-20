import type { ListSequenceStepPeopleState } from "@/shared/api/generated/model";

export type StepState = ListSequenceStepPeopleState;

/** What each number of a step means, as a heading over its names. */
export const STATE_WORDS: Record<StepState, string> = {
  reached: "reached this step",
  done: "done at this step",
  waiting: "waiting at this step",
  skipped: "skipped this step",
  replies: "replied after this step",
  meetings: "booked a meeting after this step",
  bounced: "bounced at this step",
  to_come: "still to come to this step",
};

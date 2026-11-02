import type { PaceStep, PersonPace } from "@/shared/api/generated/model";

const WORDS: Record<PersonPace["state"], string> = {
  late: "Late",
  on_time: "On time",
  not_started: "Not started",
  positive: "Positive response",
  negative: "Negative response",
  replied: "Replied",
  bounced: "Email bounced",
  meeting: "Meeting booked",
  paused: "Paused",
  finished: "Finished",
  none: "No campaign",
  do_not_contact: "Do not contact",
  opted_out: "Opted out",
  account_inactive: "Account not active",
};

export function paceWord(pace: PersonPace): string {
  if (pace.state === "late" && pace.late_days) return `${pace.late_days} ${pace.late_days === 1 ? "day" : "days"} late`;
  return WORDS[pace.state];
}

export interface PaceViewer {
  id?: string;
  isAdmin?: boolean;
  /** They can work this person, so the link can say what it does. */
  canAct: boolean;
}

export interface PaceAction {
  to: string;
  label: string;
}

const STEP_ACTIONS: Record<string, string> = { email: "Send the email", call: "Make the call", linkedin: "Do the LinkedIn step", whatsapp: "Do the WhatsApp step", task: "Do the task" };

function stepAction(step: PaceStep, prospectId: string, viewer: PaceViewer): PaceAction {
  const action = STEP_ACTIONS[step.kind] ?? "Go to the step";
  const look = `/prospects/${prospectId}?tab=outreach&step=${step.run_id}`;
  if (step.draft_id) {
    // Only its sender and admins can open someone's Review & send.
    const theirs = step.sender_id === viewer.id;
    if (!theirs && !viewer.isAdmin) return { to: look, label: "See the step" };
    return { to: `/review-send?draft=${step.draft_id}${theirs || !step.sender_id ? "" : `&rep=${step.sender_id}`}`, label: action };
  }
  if (!viewer.canAct) return { to: look, label: "See the step" };
  return { to: step.kind === "email" ? `${look}&open=1` : look, label: action };
}

/**
 * Where the links take them and what they say. A draft opens on Review & send, and an email in an unreviewed sequence opens ready to send; a rep still
 * approves it either way. Nothing else opens by itself, as a call dials when its button is pressed.
 */
export function paceActions(pace: PersonPace, prospectId: string, viewer: PaceViewer): PaceAction[] {
  if (pace.act === "response") return [{ to: `/prospects/${prospectId}?tab=activity`, label: "See the response" }];
  if (pace.act !== "step" || !pace.step) return [];
  return [pace.step, pace.also].flatMap((step) => (step ? [stepAction(step, prospectId, viewer)] : []));
}

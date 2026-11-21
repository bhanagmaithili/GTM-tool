import type { ContentPieceDetail } from "@/shared/api/generated/model";

export type StepState = "done" | "current" | "waiting" | "attention";
export interface Step {
  label: string;
  who: string | null;
  state: StepState;
  note?: string;
}

/** The vertical stepper's lines: Draft, the channel's approval steps (the piece's own chain, or one Approval), Ready to publish, Posted. Read from the piece; nothing here decides who approves. */
export function stepsOf(piece: ContentPieceDetail, attention?: string | null): Step[] {
  const status = piece.status;
  const drafting = status === "draft" || status === "sent_back";
  const rounds = piece.events.filter((event) => event.kind === "sent_back").length;
  const approved = status === "approved" || status === "posted";
  const steps: Step[] = [
    { label: "Draft", who: piece.author?.name ?? null, state: drafting ? "current" : "done", note: rounds ? `Sent back ${rounds} time${rounds === 1 ? "" : "s"}` : undefined },
  ];
  if (piece.chain.length > 0) {
    for (const step of piece.chain) {
      const own = !!piece.author?.id && step.approver?.id === piece.author.id;
      steps.push({ label: own ? "Write" : step.label, who: step.approver?.name ?? null, state: drafting ? "waiting" : approved ? "done" : step.state });
    }
  } else {
    steps.push({ label: "Approval", who: piece.approver?.name ?? null, state: approved ? "done" : status === "in_review" ? "current" : "waiting" });
  }
  steps.push({ label: "Ready to publish", who: null, state: status === "posted" ? "done" : status === "approved" ? "current" : "waiting" });
  steps.push({ label: "Posted", who: null, state: status === "posted" ? "done" : "waiting" });
  const now = steps.find((step) => step.state === "current");
  if (attention && now) Object.assign(now, { state: "attention", note: attention }); // the agent's answer failed its contract: the step it is on says so, with Studio's reason
  return steps;
}

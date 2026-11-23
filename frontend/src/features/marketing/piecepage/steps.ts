import type { ContentPieceDetail } from "@/shared/api/generated/model";
import type { FlowStep } from "./piecePageApi";

export type StepState = "done" | "current" | "waiting" | "attention";
export interface Step {
  label: string;
  who: string | null;
  state: StepState;
  note?: string;
}

/** The vertical stepper's lines: Draft, the channel's approval steps (the piece's own chain, or one Approval), Ready to publish, Posted. Read from the piece; nothing here decides who approves. */
/** Where the piece is among the run's own steps: the first step that is still to do. A draft or sent-back piece waits at the author's review (else the approval); in review at the approval; approved at the publish step; posted is past them all. */
function pointerOf(status: string, flow: { kind: string }[], chainAt: number | null = null): number {
  const at = (...kinds: string[]) => flow.findIndex((step) => kinds.includes(step.kind));
  const chainFlow = flow.map((step, i) => (step.kind === "review" || step.kind === "approve" ? i : -1)).filter((i) => i >= 0); // the steps a chain walks, in order
  const inChain = status === "in_review" && chainAt !== null && chainFlow.length > 0 ? chainFlow[Math.min(chainAt, chainFlow.length - 1)] : -1; // in review: the piece's own chain step, not the first approve step
  const found = inChain >= 0 ? inChain : status === "posted" ? flow.length : status === "approved" ? at("publish") : status === "in_review" ? at("approve") : at("review", "approve", "publish");
  return found < 0 ? flow.length : found;
}

/** The channel's own steps (the run's copy, so they never change after Send for review), each with who does it and where the piece is. */
function flowSteps(piece: ContentPieceDetail, flow: FlowStep[], attention?: string | null): Step[] {
  const named = (piece as { chain_step?: number | null }).chain_step; // the backend's own index when it sends one, else the first chain entry that is not done
  const chainAt = piece.chain.length === 0 ? null : typeof named === "number" ? named : Math.max(piece.chain.findIndex((entry) => entry.state !== "done"), 0);
  const pointer = pointerOf(piece.status, flow, chainAt);
  const rounds = piece.events.filter((event) => event.kind === "sent_back").length;
  const steps: Step[] = flow.map((step, i) => ({ label: step.label, who: step.person, state: i < pointer ? "done" : i === pointer ? "current" : "waiting" }));
  const asset = assetStepOf(flow);
  const assetLine = asset ? steps[flow.indexOf(asset)] : undefined;
  if (assetLine && !piece.link) assetLine.note = NO_ASSET; // the step is not silently "Done" with nothing behind it
  const first = steps.find((step) => step.state === "current") ?? steps[steps.length - 1];
  if (first && rounds && (piece.status === "draft" || piece.status === "sent_back")) first.note = `Sent back ${rounds} time${rounds === 1 ? "" : "s"}`;
  const now = steps.find((step) => step.state === "current");
  if (attention && now) Object.assign(now, { state: "attention", note: attention });
  return steps;
}

/** Who the piece is waiting on now: the person of its current step, else the one the piece itself names. */
export function currentPerson(steps: Step[]): string | null {
  return steps.find((step) => step.state === "current" || step.state === "attention")?.who ?? null;
}

/** An in-review piece with an open reviewer comment is with its author (the backend's waiting_on_author): the stepper puts "Now" on the author's own step, the earlier ones Done and the later ones waiting. */
export function stepsOf(piece: ContentPieceDetail, attention?: string | null, flow?: FlowStep[]): Step[] {
  const steps = baseSteps(piece, attention, flow);
  if (piece.status !== "in_review" || !piece.waiting_on_author || steps.length === 0) return steps;
  const mine = steps.findIndex((s) => !!piece.author?.name && s.who === piece.author.name && s.label !== "Ready to publish");
  const at = mine >= 0 ? mine : 0;
  return steps.map((s, i) => ({ ...s, state: i < at ? "done" : i === at ? "current" : "waiting", note: i === at ? "A reviewer's comment is open: with the author" : s.note }));
}

function baseSteps(piece: ContentPieceDetail, attention?: string | null, flow?: FlowStep[]): Step[] {
  if (flow && flow.length > 0) return flowSteps(piece, flow, attention);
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

/** The channel's Asset (design) step, if it has one (found by its label, any kind): a video's file is made outside the CRM, so the step takes a LINK to it (Drive, Figma, YouTube unlisted or any web address). No file is uploaded or stored here. */
export function assetStepOf(flow: FlowStep[]): FlowStep | undefined {
  return flow.find((step) => /asset|design/i.test(step.label)) // by its label, whatever its kind: the V10 template makes it a review step done by a person;
}

export const NO_ASSET = "No asset linked yet";

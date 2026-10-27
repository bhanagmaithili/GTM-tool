import type { StageDraft } from "./StageRow";

/**
 * The Sales Lifecycle SOP's stages that need a pipeline stage of their own. Its other steps already
 * have one, or are tracked on the meeting (the hand-off, the L1/L2/L3 prep call, the discovery
 * close-out). Without these two, a deal waiting on the customer's legal team sits in Commercial
 * negotiation and its stall time is invisible.
 */
export interface SopStage {
  step: string;
  label: string;
  /** How an existing stage shows it's already there. */
  match: RegExp;
  why: string;
  stage: Omit<StageDraft, "key" | "label">;
}

const open = { group: "active", funnel: "mofu", rules: {}, deals: 0, trashed: 0, built_in: false } as const;

export const SOP_STAGES: SopStage[] = [
  {
    step: "10",
    label: "INFOSEC / PROCUREMENT / LEGAL",
    match: /legal|procurement|infosec|security review/i,
    why: "The customer's security questionnaire, procurement and contract review",
    stage: { ...open, color: "purple", stall_days: 21, probability: 0.45 },
  },
  {
    step: "11",
    label: "INTERNAL COMMERCIAL REVIEW",
    match: /internal commercial|pricing approval|deal desk/i,
    why: "Agreeing price and terms inside Beacon before negotiating them",
    stage: { ...open, color: "amber", stall_days: 7, probability: 0.5 },
  },
];

export function missingSopStages(stages: StageDraft[]): SopStage[] {
  return SOP_STAGES.filter((sop) => !stages.some((stage) => sop.match.test(stage.label) || sop.match.test((stage.id ?? "").replace(/_/g, " "))));
}

/** The pipeline with the missing SOP stages added in the SOP's order: before Commercial negotiation, or before the closed stages. */
export function withSopStages(stages: StageDraft[], add: SopStage[], key: (index: number) => string): StageDraft[] {
  if (!add.length) return stages;
  const negotiation = stages.findIndex((stage) => stage.id === "commercial_negotiation" || /commercial negotiation/i.test(stage.label));
  const closed = stages.findIndex((stage) => stage.group === "closed");
  const at = negotiation >= 0 ? negotiation : closed >= 0 ? closed : stages.length;
  const fresh = add.map((sop, index): StageDraft => ({ ...sop.stage, key: key(index), label: sop.label }));
  return [...stages.slice(0, at), ...fresh, ...stages.slice(at)];
}

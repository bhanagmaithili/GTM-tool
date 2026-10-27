import type { SequenceStepDraft } from "@/shared/api/legacyOutreach";

const LINKEDIN = { dm: "DM", follow_up: "Follow-up", inmail: "InMail" } as const;

interface StepLike {
  type: string;
  send_via?: string | null;
  linkedin_category?: string | null;
}

/** "Email · Instantly", "LinkedIn · InMail", "Call": how a step reads in lists. */
export function stepLabel(step: StepLike): string {
  if (step.type === "call") return "Call";
  if (step.type === "linkedin") {
    const category = LINKEDIN[step.linkedin_category as keyof typeof LINKEDIN];
    return category ? `LinkedIn · ${category}` : "LinkedIn";
  }
  return step.send_via === "instantly" ? "Email · Instantly" : "Email · you send it";
}

const UNITS = [
  { unit: "days", minutes: 1440 },
  { unit: "hours", minutes: 60 },
  { unit: "minutes", minutes: 1 },
] as const;

export type DelayUnit = (typeof UNITS)[number]["unit"];

/** Minutes as the largest unit that divides them evenly: 4320 → 3 days. */
export function splitDelay(minutes: number): { amount: number; unit: DelayUnit } {
  const match = UNITS.find((entry) => minutes > 0 && minutes % entry.minutes === 0) ?? UNITS[0];
  return { amount: minutes > 0 ? minutes / match.minutes : 0, unit: match.unit };
}

export function toMinutes(amount: number, unit: DelayUnit): number {
  return Math.max(0, Math.round(amount)) * (UNITS.find((entry) => entry.unit === unit)?.minutes ?? 1);
}

/** "3 days", "2 hours", "right away". */
export function describeDelay(minutes: number): string {
  if (minutes <= 0) return "right away";
  const { amount, unit } = splitDelay(minutes);
  return `${amount} ${amount === 1 ? unit.slice(0, -1) : unit}`;
}

/** What's wrong with the draft, in the order a rep would fix it; null when it can be saved. */
export function sequenceProblem(name: string, steps: SequenceStepDraft[]): string | null {
  if (!name.trim()) return "Give the sequence a name.";
  if (!steps.length) return "Add at least one step.";
  for (const [index, step] of steps.entries()) {
    const label = `Step ${index + 1}`;
    if (index > 0 && step.delay_minutes <= 0) return `${label} needs a wait after the step before it.`;
    if (step.type === "email" && step.send_via === "instantly" && !step.instantly_campaign_id) return `${label}: pick the Instantly campaign.`;
    if (step.type === "linkedin" && !step.linkedin_category) return `${label}: pick the kind of LinkedIn touch.`;
  }
  return null;
}

import type { TagColor } from "@/shared/ui";

export const RHYTHMS = [
  { value: "weekly", label: "Every week" },
  { value: "monthly", label: "Every month" },
  { value: "custom", label: "Every N days" },
] as const;

export const STEP_KINDS = [
  { value: "theme_request", label: "Give the theme" },
  { value: "agent", label: "Draft" },
  { value: "review", label: "Review" },
  { value: "approve", label: "Approve" },
  { value: "publish", label: "Publish and mark as posted" },
] as const;

export const SEQ_STATUS: Record<string, { label: string; color: TagColor }> = {
  draft: { label: "Draft", color: "gray" },
  awaiting_approval: { label: "Awaiting approval", color: "blue" },
  approved: { label: "Approved", color: "green" },
  paused: { label: "Paused", color: "amber" },
};

export const rhythmText = (rhythm: string, days: number | null | undefined) => (rhythm === "custom" ? `Every ${days ?? "?"} days` : (RHYTHMS.find((r) => r.value === rhythm)?.label ?? rhythm));
export const stepLabel = (kind: string) => STEP_KINDS.find((s) => s.value === kind)?.label ?? kind;

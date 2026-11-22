import type { ChannelTemplateOptions, TemplateStep } from "@/shared/api/generated/model";
import { Tag } from "@/shared/ui";

/** An AUTOMATIC step: an agent step the system runs by itself (agent action gap, audit or none): nobody picks a person or an agent for it, so the editor shows it as Automatic with its timing, never "Person: owner" or "Choose an agent / Required before drafting". A step whose agent action is draft keeps its agent chooser. */
export const isAutomatic = (step: Pick<TemplateStep, "kind" | "who" | "agent_action">): boolean => step.kind === "agent" && step.who === "agent" && ["gap", "audit", "none"].includes(step.agent_action ?? "");

const SCHEDULE = { weekly: "Weekly on Monday", monthly: "Monthly" } as const;
const NEXT = { weekly: "Next weekly run", monthly: "Next monthly run" } as const;
const label = (options: { value: string; label: string }[] | undefined, value: string | null | undefined) => options?.find((o) => o.value === value)?.label;

/** The timing line of an automatic step: the audit runs on the Audit section's Run value; a re-check (or any automatic step after it) is the next run of that schedule; without a schedule, the step's own Starts and Due, else that it runs by itself. */
export function automaticLine(step: Pick<TemplateStep, "agent_action" | "starts" | "due">, options: Pick<ChannelTemplateOptions, "starts" | "dues">, schedule?: string | null, afterAudit = false): string {
  const run = schedule === "weekly" || schedule === "monthly" ? schedule : null;
  if (run && step.agent_action === "audit" && !afterAudit) return SCHEDULE[run]; // the audit itself runs on the schedule; an automatic step that FOLLOWS it (the Re-check) is the next run of it
  if (run) return NEXT[run];
  const own = [label(options.starts, step.starts), label(options.dues, step.due)].filter(Boolean).join(" · ");
  return own || "Runs by itself";
}

export function AutomaticStep({ step, n, options, schedule, afterAudit = false }: { step: TemplateStep; n: number; options: ChannelTemplateOptions; schedule?: string | null; afterAudit?: boolean }) {
  return (
    <span className="flex flex-wrap items-center gap-2" data-testid={`step-${n}-automatic`}>
      <Tag color="gray">Automatic</Tag>
      <span className="text-xs text-fg-muted">{automaticLine(step, options, schedule, afterAudit)}</span>
    </span>
  );
}

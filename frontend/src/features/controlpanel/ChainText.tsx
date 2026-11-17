import type { PlanChain, PlanChainStep } from "@/shared/api/generated/model";

/** One step in words: the person, or the role with its holder, or the role with nobody yet (amber). An optional step says so. */
function Step({ step, showStage }: { step: PlanChainStep; showStage: boolean }) {
  const stage = step.stage ?? 1;
  const prefix = showStage && stage > 1 ? `stage ${stage}: ` : "";
  const tail = step.optional ? " (optional)" : "";
  if (step.nobody) return <span className="text-amber-700 dark:text-amber-400">{prefix}{step.role_label ?? step.label}: nobody yet{tail}</span>;
  const name = step.who ?? step.role_label ?? step.label;
  return <span>{prefix}{name}{step.who && step.role_label ? ` (${step.role_label})` : ""}{tail}</span>;
}

/** The approval chain of the channel's content kind(s), exactly as Approval settings stores it: "Harika, then Priya (the product reviewer), then Raghav". One line per kind when there are several. */
export function ChainText({ chains }: { chains: PlanChain[] }) {
  return (
    <span className="flex flex-col gap-1">
      {chains.map((c) => {
        const showStage = new Set(c.steps.map((s) => s.stage ?? 1)).size > 1;
        return (
          <span key={c.kind} className="block">
            {chains.length > 1 ? <span className="text-xs text-fg-muted">{c.kind_label}: </span> : null}
            {c.steps.map((s, i) => <span key={`${s.label}-${i}`}>{i > 0 ? ", then " : ""}<Step step={s} showStage={showStage} /></span>)}
          </span>
        );
      })}
    </span>
  );
}

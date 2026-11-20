import type { StepStrip } from "@/shared/api/generated/model";

const SEGMENT = { done: "bg-success", current: "bg-brand", todo: "bg-line" } as const;
const WORD = { done: "done", current: "now", todo: "to do" } as const;

/** One segment per step: done green, current in the accent colour, to do grey. The words are always written, so colour is never the only signal. */
export function ProgressStrip({ steps }: { steps: StepStrip[] }) {
  if (steps.length === 0) return null;
  return (
    <ol className="flex gap-1" aria-label="Steps of this period">
      {steps.map((step) => (
        <li key={step.position} className={`h-1.5 flex-1 rounded-full ${SEGMENT[step.state]}`} title={`${step.label}: ${WORD[step.state]}`}>
          <span className="sr-only">{`${step.position}. ${step.label}: ${WORD[step.state]}`}</span>
        </li>
      ))}
    </ol>
  );
}

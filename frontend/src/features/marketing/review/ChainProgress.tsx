import type { ChainState } from "@/shared/api/generated/model";
import { Tag } from "@/shared/ui";

const TONE = { done: "green", current: "blue", waiting: "gray" } as const;
const WORD = { done: "Done", current: "Now", waiting: "Next" } as const;

/** The approval steps a piece goes through, when its kind has more than one: who each is for and which is the current one. Nothing is shown for a single approval. */
export function ChainProgress({ steps }: { steps: ChainState[] }) {
  if (steps.length === 0) return null;
  return (
    <section aria-label="Approval steps" className="flex flex-col gap-1.5">
      <h3 className="text-sm font-medium">Approval steps</h3>
      <ol className="flex flex-col gap-1.5">
        {steps.map((step, index) => (
          <li key={`${index}-${step.label}`} className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
            <Tag color={TONE[step.state]}>{WORD[step.state]}</Tag>
            <span className="font-medium">{step.label}</span>
            <span className="text-fg-muted">{step.approver ? step.approver.name : "the account owner"}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

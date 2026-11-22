import type { ChainState } from "@/shared/api/generated/model";
import { Tag } from "@/shared/ui";

const TONE = { done: "green", current: "blue", waiting: "gray" } as const;
const WORD = { done: "Done", current: "Now", waiting: "Next" } as const;

/** The approval steps a piece goes through, when its kind has more than one: who each is for and which is the current one (the only statement of who does what). A step the author owns reads "Write (name)". Nothing is shown for a single approval. */
export function ChainProgress({ steps, authorId }: { steps: ChainState[]; authorId?: string | null }) {
  if (steps.length === 0) return null;
  const last = [...steps].reverse().find((step) => step.state === "done");
  const next = steps.find((step) => step.state !== "done");
  return (
    <section aria-label="Approval steps" className="flex flex-col gap-1.5">
      <h3 className="text-sm font-medium">Approval steps</h3>
      {last && next ? (
        <p role="status" className="rounded-md border border-line bg-surface-muted px-2 py-1 text-sm">
          <span className="font-medium">{last.label} approved, final approval needed.</span> <span className="text-fg-muted">Next: {next.label}{next.approver ? ` (${next.approver.name})` : ""}. The first Approve is not the last.</span>
        </p>
      ) : null}
      <ol className="flex flex-col gap-1.5">
        {steps.map((step, index) => (
          <li key={`${index}-${step.label}`} className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
            <Tag color={TONE[step.state]}>{WORD[step.state]}</Tag>
            {authorId && step.approver?.id === authorId ? (
              <span className="font-medium">Write ({step.approver.name})</span> // the author's own step is the writing, never an Approve of their own work
            ) : (
              <>
                <span className="font-medium">{step.label}</span>
                <span className="text-fg-muted">{step.approver?.name ?? "to be decided"}</span>
              </>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

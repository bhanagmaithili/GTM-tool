import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { Tag } from "@/shared/ui";
import type { FlowStep } from "./piecePageApi";
import { stepsOf } from "./steps";

const TONE = { done: "green", current: "blue", waiting: "gray", attention: "red" } as const;
const WORD = { done: "Done", current: "Now", waiting: "Next", attention: "Needs attention" } as const;

/** Where the piece is, top to bottom, in the channel's own steps. */
export function PieceStepper({ piece, attention, flow }: { piece: ContentPieceDetail; attention?: string | null; flow?: FlowStep[] }) {
  return (
    <ol aria-label="Where this piece is" className="flex flex-col gap-0">
      {stepsOf(piece, attention, flow).map((step, index, all) => (
        <li key={`${index}-${step.label}`} className="flex gap-3">
          <div className="flex flex-col items-center">
            <span className={`mt-1 size-3 rounded-full ${step.state === "done" ? "bg-success" : step.state === "attention" ? "bg-danger" : step.state === "current" ? "bg-brand" : "bg-line"}`} aria-hidden />
            {index < all.length - 1 ? <span className="w-px grow bg-line" aria-hidden /> : null}
          </div>
          <div className="flex flex-col gap-0.5 pb-4 text-sm">
            <span className="flex items-center gap-2 font-medium">
              {step.label}
              <Tag color={TONE[step.state]}>{WORD[step.state]}</Tag>
            </span>
            {step.who ? <span className="text-fg-muted">{step.who}</span> : null}
            {step.note ? <span className={step.state === "attention" ? "text-danger" : "text-fg-muted"} role={step.state === "attention" ? "alert" : undefined}>{step.note}</span> : null}
          </div>
        </li>
      ))}
    </ol>
  );
}

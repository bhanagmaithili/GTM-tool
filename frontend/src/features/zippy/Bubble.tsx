import { Check, Copy, TriangleAlert } from "lucide-react";

import type { Card, RecordLink } from "@/shared/api/generated/model";
import { Tooltip, toast } from "@/shared/ui";
import { ActionCard } from "./ActionCard";
import { Markdown } from "./Markdown";
import { plainText } from "./parseMarkdown";
import { Working, ZippyMark } from "./ZippyMark";

export function UserBubble({ text, playbook }: { text: string; playbook?: string | null }) {
  return (
    <div className="flex flex-col items-end gap-1">
      {playbook ? <span className="text-[11px] font-medium text-brand-strong">{playbook}</span> : null}
      <p className="max-w-[85%] rounded-2xl rounded-br-md bg-surface-overlay px-3 py-2 text-sm whitespace-pre-wrap text-fg">{text}</p>
    </div>
  );
}

interface ZippyProps {
  text: string;
  steps: { label: string; error?: boolean }[];
  cards: Card[];
  records?: Record<string, RecordLink>;
  doing?: string | null;
  cost?: number | null;
  onDecided?: () => void;
  /** The answer is still streaming: its cards aren't saved yet, so they show but can't be applied. */
  writing?: boolean;
}

/** One answer: the steps Zippy took, what it says (records as chips), and the cards it proposes. */
export function ZippyBubble({ text, steps, cards, records, doing, cost, onDecided = () => undefined, writing = false }: ZippyProps) {
  const copy = () => {
    void navigator.clipboard.writeText(plainText(text));
    toast.success("Copied");
  };
  return (
    <div className="flex gap-2.5">
      <ZippyMark className="mt-0.5 size-6" />
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        {steps.length ? (
          <p className="flex flex-wrap gap-x-2.5 gap-y-0.5 text-[11px] text-fg-subtle">
            {steps.map((step, index) => (
              <span key={index} className="inline-flex items-center gap-1">
                {step.error ? <TriangleAlert aria-hidden className="size-3 text-warning" /> : <Check aria-hidden className="size-3 text-brand-strong" />}
                {step.label}
              </span>
            ))}
          </p>
        ) : null}
        {text ? <Markdown text={text} records={records} /> : null}
        {doing ? <Working label={doing} /> : null}
        {cards.map((card) => (
          <ActionCard key={card.id} card={card} onDecided={onDecided} writing={writing} />
        ))}
        {cost !== undefined && !doing ? (
          <div className="flex items-center gap-2 text-[11px] text-fg-subtle">
            <Tooltip content="Copy the answer">
              <button type="button" aria-label="Copy the answer" onClick={copy} className="rounded p-0.5 hover:bg-surface-overlay hover:text-fg">
                <Copy className="size-3" />
              </button>
            </Tooltip>
            {cost ? <span>{`≈ $${cost < 0.01 ? cost.toFixed(4) : cost.toFixed(2)}`}</span> : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}

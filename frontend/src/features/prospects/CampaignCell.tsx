import type { ProspectListItem } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Tooltip } from "@/shared/ui";

type State = NonNullable<NonNullable<ProspectListItem["campaign"]>["latest_state"]>;

// Section 37's colours, for when it says how the latest touch landed.
const DOT: Record<State, string> = { planned: "border border-dashed border-fg-subtle", sent: "bg-tag-amber-fg", positive: "bg-tag-green-fg", negative: "bg-tag-red-fg", meeting: "bg-tag-blue-fg" };
const WORDS: Record<State, string> = { planned: "Not sent yet.", sent: "Sent, no response yet.", positive: "Positive response.", negative: "Negative response.", meeting: "Meeting booked." };

/** Which sequence, and how far along. */
export function CampaignCell({ p }: { p: Pick<ProspectListItem, "campaign"> }) {
  const c = p.campaign;
  if (!c) return <span className="text-fg-subtle">—</span>;
  const state = c.latest_state;
  return (
    <Tooltip content={`${c.sequence_name}, step ${c.step} of ${c.of}. ${state ? `${WORDS[state]} ` : ""}${c.reviewed ? "Drafts wait on Review & send." : "Sends by itself."}`}>
      <span className="flex items-center gap-1.5 whitespace-nowrap text-sm">
        {state ? <span aria-hidden className={cn("size-2 shrink-0 rounded-full", DOT[state])} /> : null}
        <span className="block max-w-20 truncate text-fg">{c.sequence_name}</span>
        <span className="text-xs text-fg-subtle tabular-nums">
          {c.step} of {c.of}
        </span>
      </span>
    </Tooltip>
  );
}

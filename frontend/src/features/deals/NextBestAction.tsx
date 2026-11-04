import { ArrowDownToLine, Sparkles } from "lucide-react";

import { NEXT_ACTION_LABEL, noteSections } from "@/features/dealcycle/dealNote";
import { useGetDealCycle } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { DealOptions } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Button, Skeleton } from "@/shared/ui";

interface Props {
  dealId: string;
  stages?: DealOptions["stages"];
  now: Date;
  /** Copy it into Next step, where it gets a due date and a reminder. Left out when the viewer can't edit. */
  onUse?: (action: string) => void;
}

/** The deal note's next best action, beside Next step on the Overview (it's also in the Deal cycle tab's note). */
export function NextBestAction({ dealId, stages, now, onUse }: Props) {
  const cycle = useGetDealCycle(dealId);
  const { nextAction } = noteSections(cycle.data?.note, stages);
  return (
    <section data-tour="deal-next-best-action">
      <h3 className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-fg-muted">
        <Sparkles aria-hidden className="size-3.5" /> {NEXT_ACTION_LABEL}
      </h3>
      <div className="h-full rounded-lg border border-line bg-surface-overlay px-3.5 py-3">
        {cycle.isLoading ? (
          <Skeleton className="h-10" />
        ) : nextAction ? (
          <>
            <p className="text-sm break-words text-fg">{nextAction}</p>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-fg-subtle">
              {cycle.data?.note_at ? <span>From the deal note, {formatRelative(cycle.data.note_at, now)}</span> : null}
              {onUse ? (
                <Button size="xs" className="ml-auto" onClick={() => onUse(nextAction)}>
                  <ArrowDownToLine /> Make it the next step
                </Button>
              ) : null}
            </div>
          </>
        ) : (
          <p className="text-sm text-fg-subtle">None yet. The deal note suggests one after the first meeting or reply.</p>
        )}
      </div>
    </section>
  );
}

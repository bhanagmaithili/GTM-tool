import { X } from "lucide-react";

import { Button } from "@/shared/ui";
import { describePlanFilter, type PlanFilter } from "./planFilter";

/** What a Quota link filtered this page to, with the count it came for and a way back. */
export function PlanFilterChip({ filter, labels, who, total, points, noun = "meeting", onClear }: { filter: PlanFilter; labels: Record<string, string>; who?: string; total: number | undefined; points?: number | null; noun?: string; onClear: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-surface-raised px-3 py-2 text-sm" data-tour="plan-filter">
      <span className="text-fg">
        From Quota: {describePlanFilter(filter, labels, who)}
        {total !== undefined ? ` · ${total} ${total === 1 ? noun : `${noun}s`}${points !== undefined && points !== null ? `, ${points} ${points === 1 ? "point" : "points"}` : ""}` : ""}
      </span>
      <Button size="sm" variant="ghost" onClick={onClear}>
        <X /> Clear
      </Button>
    </div>
  );
}

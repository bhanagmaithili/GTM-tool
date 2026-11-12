import { X } from "lucide-react";

import { Button } from "@/shared/ui";
import { DRILLS, describeDrill, type DrillFilter } from "./drillFilter";

/** What a My numbers link filtered this page to, with the count it came for and a way back. */
export function DrillFilterChip({ filter, total, onClear }: { filter: DrillFilter; total: number | undefined; onClear: () => void }) {
  const noun = DRILLS[filter.key]?.noun ?? "row";
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-surface-raised px-3 py-2 text-sm" data-tour="drill-filter">
      <span className="text-fg">
        From My numbers: {describeDrill(filter)}
        {total !== undefined ? ` · ${total.toLocaleString("en-US")} ${total === 1 ? noun : noun === "person" ? "people" : `${noun}s`}` : ""}
      </span>
      <Button size="sm" variant="ghost" onClick={onClear}>
        <X /> Clear
      </Button>
    </div>
  );
}

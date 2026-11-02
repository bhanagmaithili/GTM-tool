import { Link } from "react-router-dom";

import type { CloseDate } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { Button, Dialog } from "@/shared/ui";
import { dealReason } from "../queue/dealRows";
import { CloseDateInput } from "../queue/kinds/DealInputs";
import type { DealRow } from "../queue/types";

/** Deals going quiet, one line each: what the tag says, and the next best action. */
export function DealsSheet({ rows, title, onClose }: { rows: DealRow[]; title: string; onClose: () => void }) {
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} side="right" title={title}>
      <ul className="flex flex-col divide-y divide-line-subtle">
        {rows.map((row) => {
          const reason = dealReason(row);
          const why = [row.engagement?.label ?? reason.tag?.label ?? reason.text, row.nextAction].filter(Boolean).join(" · ");
          return (
            <li key={row.id} className="flex min-w-0 items-center gap-3 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-fg">{row.name}</p>
                {why ? <p className="truncate text-xs text-fg-muted" title={why}>{why}</p> : null}
              </div>
              <Button asChild size="sm">
                <Link to={`/deals/${row.id}?tab=cycle`}>Open deal</Link>
              </Button>
            </li>
          );
        })}
      </ul>
    </Dialog>
  );
}

/** Deals the forecast can't place: a date per deal, saved one at a time. */
export function CloseDatesSheet({ deals, canAct, onClose }: { deals: CloseDate[]; canAct: boolean; onClose: () => void }) {
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} side="right" title={`${deals.length} close dates to fix`} description="The forecast reads these dates. Set when each deal will really close.">
      <ul className="flex flex-col divide-y divide-line-subtle">
        {deals.map((deal) => (
          <li key={deal.id} className="flex flex-col gap-1.5 py-2.5">
            <Link to={`/deals/${deal.id}`} className="truncate text-sm font-medium text-fg hover:underline">
              {deal.name}
            </Link>
            <p className="text-xs text-fg-muted">{deal.close_date ? `Was due to close ${formatDay(deal.close_date)}` : "No close date"}</p>
            {canAct ? <CloseDateInput deal={deal} /> : null}
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

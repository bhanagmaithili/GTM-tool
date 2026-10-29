import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { getGetMyDayQueryKey } from "@/shared/api/generated/my-day/my-day";
import type { CloseDate } from "@/shared/api/generated/model";
import { updateDeal } from "@/shared/api/legacy";
import { formatDay } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Button, Input, toast } from "@/shared/ui";

/**
 * Deals the forecast can't place: the close date has passed, or a stage that shows one has none. Asked once a week;
 * "Not this week" hides it until Monday.
 */
export function CloseDates({ deals, canAct, onSnooze }: { deals: CloseDate[]; canAct: boolean; onSnooze: () => void }) {
  const queryClient = useQueryClient();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState<string | null>(null);
  const save = async (deal: CloseDate, closeDate: string | null) => {
    setSaving(deal.id);
    try {
      await updateDeal(deal.id, { close_date: closeDate });
      toast.success(closeDate ? `Close date set to ${formatDay(closeDate)}` : "Close date cleared", { description: deal.name });
      void queryClient.invalidateQueries({ queryKey: getGetMyDayQueryKey() });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The close date didn't save");
    } finally {
      setSaving(null);
    }
  };
  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-fg-muted">The forecast reads these dates. Set when each deal will really close.</p>
      <ul className="flex flex-col gap-2">
        {deals.map((deal) => {
          const draft = drafts[deal.id] ?? "";
          return (
            <li key={deal.id} className="rounded-lg border border-line p-2.5 text-sm">
              <Link to={`/deals/${deal.id}`} className="font-medium text-fg hover:underline">
                {deal.name}
              </Link>
              <div className="text-xs text-fg-muted">
                {deal.stage_label} · {money(deal.value, deal.currency)}
                {deal.account ? ` · ${deal.account.name}` : ""}
              </div>
              <div className={deal.close_date ? "mt-1 text-xs text-danger" : "mt-1 text-xs text-warning"}>
                {deal.close_date ? `Was due to close ${formatDay(deal.close_date)}` : "No close date"}
              </div>
              {canAct ? (
                <form
                  className="mt-1.5 flex flex-wrap gap-1.5"
                  onSubmit={(event) => {
                    event.preventDefault();
                    if (draft) void save(deal, draft);
                  }}
                >
                  <Input
                    type="date"
                    aria-label={`New close date for ${deal.name}`}
                    className="h-8 w-40"
                    value={draft}
                    onChange={(event) => setDrafts((current) => ({ ...current, [deal.id]: event.target.value }))}
                  />
                  <Button type="submit" size="sm" disabled={!draft || saving === deal.id}>
                    Save
                  </Button>
                  {deal.close_date ? (
                    <Button type="button" size="sm" variant="ghost" disabled={saving === deal.id} onClick={() => void save(deal, null)}>
                      Clear it
                    </Button>
                  ) : null}
                </form>
              ) : null}
            </li>
          );
        })}
      </ul>
      {canAct ? (
        <Button size="sm" variant="ghost" className="self-start" onClick={onSnooze}>
          Not this week
        </Button>
      ) : null}
    </div>
  );
}

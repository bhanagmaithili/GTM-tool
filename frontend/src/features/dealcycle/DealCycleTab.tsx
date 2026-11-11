import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetDealCycleCountQueryKey, getGetDealCycleReviewQueryKey, useGetDealCycleReview } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { formatNumber } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, Skeleton } from "@/shared/ui";
import { DealCycleCard } from "./DealCycleCard";
import { IgnoredNudges } from "./IgnoredNudges";

/** Everything the deal assistant has written that needs a rep: messages, invites and documents (spec 33.7). */
export function DealCycleTab({ repId, onOpenProspecting }: { repId?: string; onOpenProspecting?: () => void }) {
  const queryClient = useQueryClient();
  // Done here this visit, so the next card is the next one still waiting (53.5, Tier 1: within this tab).
  const [done, setDone] = useState<ReadonlySet<string>>(new Set());
  const [through, setThrough] = useState(false);
  const query = useGetDealCycleReview(repId ? { rep: repId } : undefined, { query: { refetchInterval: 60_000 } });
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: getGetDealCycleReviewQueryKey() });
    void queryClient.invalidateQueries({ queryKey: getGetDealCycleCountQueryKey() });
  };
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data) return <ErrorState title="The Deal cycle tab didn't load" action={<Button onClick={() => void query.refetch()}>Try again</Button>} />;
  const { cards, sent } = query.data;
  const next = (after: string) => {
    const handled = new Set(done).add(after);
    setDone(handled);
    const following = cards.slice(cards.findIndex((card) => card.id === after) + 1).find((card) => !handled.has(card.id));
    setThrough(!following);
    if (following) document.getElementById(`cycle-${following.id}`)?.focus();
  };
  const left = cards.filter((card) => !done.has(card.id)).length;
  return (
    <div className="flex flex-col gap-4">
      {through && done.size ? (
        <p role="status" className="rounded-md border border-line bg-surface-overlay px-3 py-2 text-sm text-fg">
          You&apos;re through this list: {formatNumber(done.size)} done, {formatNumber(left)} left.{" "}
          {onOpenProspecting ? (
            <button type="button" className="text-accent hover:underline" onClick={onOpenProspecting}>
              Open Prospecting
            </button>
          ) : null}
        </p>
      ) : null}
      {cards.length ? null : <EmptyState title="Nothing waiting" description="Briefs, follow-ups and documents land here as meetings get booked and held." />}
      {cards.map((card, index) => (
        <DealCycleCard key={card.id} card={card} tour={`cycle-card-${index}`} onChanged={refresh} onNext={() => next(card.id)} />
      ))}
      {sent.length ? (
        <details className="rounded-lg border border-line p-3 text-sm">
          <summary className="cursor-pointer font-medium text-fg">Sent lately ({sent.length})</summary>
          <div className="mt-3 flex flex-col gap-3">
            {sent.map((card) => (
              <DealCycleCard key={card.id} card={card} onChanged={refresh} />
            ))}
          </div>
        </details>
      ) : null}
      <IgnoredNudges />
    </div>
  );
}

import { useQueryClient } from "@tanstack/react-query";

import { getGetDealCycleCountQueryKey, getGetDealCycleReviewQueryKey, useGetDealCycleReview } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { Button, EmptyState, ErrorState, Skeleton } from "@/shared/ui";
import { DealCycleCard } from "./DealCycleCard";

/** Everything the deal assistant has written that needs a rep: messages, invites and documents (spec 33.7). */
export function DealCycleTab({ repId }: { repId?: string }) {
  const queryClient = useQueryClient();
  const query = useGetDealCycleReview(repId ? { rep: repId } : undefined, { query: { refetchInterval: 60_000 } });
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: getGetDealCycleReviewQueryKey() });
    void queryClient.invalidateQueries({ queryKey: getGetDealCycleCountQueryKey() });
  };
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data) return <ErrorState title="The Deal cycle tab didn't load" action={<Button onClick={() => void query.refetch()}>Try again</Button>} />;
  const { cards, sent } = query.data;
  return (
    <div className="flex flex-col gap-4">
      {cards.length ? null : <EmptyState title="Nothing waiting" description="Briefs, follow-ups and documents land here as meetings get booked and held." />}
      {cards.map((card, index) => (
        <DealCycleCard key={card.id} card={card} tour={`cycle-card-${index}`} onChanged={refresh} />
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
    </div>
  );
}

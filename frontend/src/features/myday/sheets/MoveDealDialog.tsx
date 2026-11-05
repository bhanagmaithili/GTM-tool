import { StageMoveDialog } from "@/features/deals/StageMoveDialog";
import { useGetDeal, useGetDealOptions } from "@/shared/api/generated/deals/deals";

/** The usual stage move, opened from My day: the same dialog, MEDDPICC check and all, as on the deal or the meeting page. */
export function MoveDealDialog({ dealId, to, onClose }: { dealId: string; to: string; onClose: () => void }) {
  const deal = useGetDeal(dealId);
  const { data: options } = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  return deal.data ? <StageMoveDialog move={{ deal: deal.data, to }} options={options} onClose={onClose} /> : null;
}

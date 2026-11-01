import { useGetDealMomentum } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { cn } from "@/shared/lib/cn";
import { Tooltip } from "@/shared/ui";

const WORDS: Record<string, string> = { slowing: "Slowing", stalled: "Stalled" };

/** A blinking marker for a deal that's slowing or stalled (spec 33.4). On track shows nothing. */
export function MomentumDot({ momentum, className }: { momentum: string | null | undefined; className?: string }) {
  if (!momentum || !WORDS[momentum]) return null;
  const color = momentum === "stalled" ? "bg-danger" : "bg-warning";
  return (
    <Tooltip content={WORDS[momentum]}>
      <span role="img" aria-label={WORDS[momentum]} className={cn("relative inline-flex size-2.5 shrink-0", className)} data-tour="momentum-marker">
        <span className={cn("absolute inline-flex size-full rounded-full opacity-70 motion-safe:animate-ping", color)} />
        <span className={cn("relative inline-flex size-2.5 rounded-full", color)} />
      </span>
    </Tooltip>
  );
}

/** Which deals have a marker. One request, however many cards are on the board. */
export function DealMomentum({ dealId }: { dealId: string }) {
  const { data } = useGetDealMomentum({ query: { staleTime: 30_000, refetchInterval: 60_000 } });
  return <MomentumDot momentum={data?.find((row) => row.deal_id === dealId)?.momentum} />;
}

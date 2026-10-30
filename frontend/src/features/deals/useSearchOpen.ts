import { useEffect, useRef, useState } from "react";

import type { DealCard } from "@/shared/api/generated/model";

/** The deal a search most likely means: its exact name, then a name that starts with it, then the first on the board. */
export function bestMatch(deals: DealCard[], q: string): DealCard | undefined {
  const query = q.trim().toLowerCase();
  const name = (deal: DealCard) => deal.name.toLowerCase();
  return deals.find((deal) => name(deal) === query) ?? deals.find((deal) => name(deal).startsWith(query)) ?? deals[0];
}

/**
 * Searching for a deal opens it in the side panel: a single match opens by itself, and Enter opens the best match,
 * once its results are in. Each search opens at most once, so closing the panel doesn't bring it back.
 */
export function useSearchOpen({ q, deals, settled, open, search }: { q: string; deals: DealCard[] | undefined; settled: boolean; open: (id: string) => void; search: (q: string) => void }) {
  const [wanted, setWanted] = useState<string | null>(null);
  const opened = useRef("");
  useEffect(() => {
    if (!q || !settled || !deals?.length) return;
    const asked = wanted === q;
    if (!asked && (deals.length !== 1 || opened.current === q)) return;
    const deal = bestMatch(deals, q);
    if (!deal) return;
    opened.current = q;
    setWanted(null);
    open(deal.id);
  }, [deals, open, q, settled, wanted]);
  return (next: string) => {
    if (next !== q) search(next);
    setWanted(next);
  };
}

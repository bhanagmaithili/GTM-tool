import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { getGetDealReadinessQueryKey, useGetDealReadiness, useReadDealNotes } from "@/shared/api/generated/meddpicc/meddpicc";
import { getGetDealQueryKey } from "@/shared/api/generated/deals/deals";
import type { DealOptions, ItemCheck } from "@/shared/api/generated/model";

export const LEVEL_NAMES = ["Not started", "Identified", "Validated", "Confirmed"] as const;

/** What a level means for an item, in the workspace's own words (Settings → Fields & options). */
export function definitionOf(options: DealOptions | undefined, key: string, level: number): string | undefined {
  return options?.meddpicc_definitions.find((option) => option.value === `${key}:${level}`)?.hint ?? undefined;
}

/** The level choices for an item, each with what it means on hover. */
export function levelChoices(options: DealOptions | undefined, key: string) {
  return (options?.meddpicc_levels ?? []).map((level) => ({ value: level.value, label: level.label, hint: definitionOf(options, key, Number(level.value)) }));
}

/** "Validated · the notes back it", "Validated needed, you have Identified", ... */
export function itemLine(item: ItemCheck): string {
  const need = LEVEL_NAMES[item.needed];
  if (item.state === "ok") return `${need} · the notes back it`;
  if (item.state === "level") return `${need} needed, you have ${LEVEL_NAMES[item.level]}`;
  if (item.state === "unread") return `${need} needed · the notes haven't been read yet`;
  return `${need} needed · the notes back ${LEVEL_NAMES[item.supports ?? 0]}`;
}

/** On the MEDDPICC tab: "This stage asks Validated; you have Identified." */
export function askedLine(item: ItemCheck): string {
  const need = LEVEL_NAMES[item.needed];
  if (item.state === "ok") return `This stage asks ${need}, and the notes back it.`;
  if (item.state === "level") return `This stage asks ${need}; you have ${LEVEL_NAMES[item.level]}.`;
  if (item.state === "unread") return `This stage asks ${need}; the notes haven't been read yet.`;
  return `This stage asks ${need}; the notes back ${LEVEL_NAMES[item.supports ?? 0]}.`;
}

/**
 * Where a move (or, with no stage, the deal's own stage) stands on MEDDPICC. When the notes changed since Beacon AI
 * last read them, it reads them once by itself, so what's shown is up to date.
 */
export function useReadiness(dealId: string, stage: string | undefined, enabled = true) {
  const queryClient = useQueryClient();
  const params = stage ? { stage } : undefined;
  const query = useGetDealReadiness(dealId, params, { query: { enabled: enabled && Boolean(dealId) } });
  const read = useReadDealNotes({
    mutation: {
      onSuccess: (fresh) => {
        queryClient.setQueryData(getGetDealReadinessQueryKey(dealId, params), fresh);
        // The MEDDPICC cards read the deal itself: without this they keep "hasn't read this item" after a good read (5 Nov).
        void queryClient.invalidateQueries({ queryKey: getGetDealQueryKey(dealId) });
      },
    },
  });
  const asked = useRef<string | null>(null);
  const unread = Boolean(query.data?.items.some((item) => item.state === "unread"));
  useEffect(() => {
    const key = `${dealId}:${stage ?? ""}`;
    if (!unread || asked.current === key) return;
    asked.current = key;
    read.mutate({ dealId, params });
    // Once per deal and stage: a read that can't run says why, and the rep can ask again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [unread, dealId, stage]);
  return { ...query, reading: read.isPending, readAgain: () => read.mutateAsync({ dealId, params }) };
}

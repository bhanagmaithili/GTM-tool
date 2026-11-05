import { useEffect, useRef, useState } from "react";

import type { DraftCard } from "@/shared/api/generated/model";
import { toast } from "@/shared/ui";
import { isWaitingForLinkedIn, progressOf } from "./linkedinProgress";

/**
 * The steps that were waiting for LinkedIn and have just been confirmed, kept to show "Confirmed ✓" until the screen is next loaded, so a card
 * that leaves the queue the moment Watchtower confirms it doesn't just vanish and leave the rep wondering whether it worked.
 */
export function useJustConfirmed(cards: readonly DraftCard[]): DraftCard[] {
  const waiting = useRef(new Map<string, DraftCard>());
  const [confirmed, setConfirmed] = useState<DraftCard[]>([]);
  useEffect(() => {
    const now = new Map(cards.map((card) => [card.id, card]));
    const done: DraftCard[] = [];
    for (const [id, before] of waiting.current) {
      const card = now.get(id);
      if (card && isWaitingForLinkedIn(card)) continue;
      // Gone from the list, or confirmed in it: it went.
      const stamp = (card ? progressOf(card).linkedin_confirmed_at : null) ?? new Date().toISOString();
      done.push({ ...(card ?? before), linkedin_state: "confirmed", linkedin_confirmed_at: stamp } as DraftCard);
      waiting.current.delete(id);
    }
    for (const card of cards) if (isWaitingForLinkedIn(card)) waiting.current.set(card.id, card);
    if (done.length) {
      setConfirmed((current) => [...done, ...current.filter((one) => !done.some((card) => card.id === one.id))]);
      for (const card of done) toast.success(`Confirmed ✓ ${card.contact.name ?? "LinkedIn"}`, { description: "Watchtower saw it sent on LinkedIn." });
    }
  }, [cards]);
  return confirmed;
}

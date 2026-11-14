import { UserSearch } from "lucide-react";
import { useState } from "react";

import type { AddressFinding, DraftCard } from "@/shared/api/generated/model";
import { outreachDraftFindLinkedin } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button } from "@/shared/ui";
import { AddressSuggestion } from "./AddressSuggestion";
import { keptFinding, lacksAddress } from "./cardFacts";

/**
 * On a Review & send row whose LinkedIn step has no address (Rakesh, 14 Nov 2026): Find their LinkedIn, or the page already kept for them with Accept or Reject, without opening the card.
 * The paste box and Could not find them are in the card. Nothing here when they said they can't be found, or once the address is saved.
 */
export function AddressNeeded({ card, onChanged }: { card: DraftCard; onChanged: () => void }) {
  const [finding, setFinding] = useState<AddressFinding | null>(() => keptFinding(card));
  const [searching, setSearching] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  if (!lacksAddress(card) || card.status === "sent" || card.address_hint?.not_found) return null;
  const find = async () => {
    setSearching(true);
    setNote(null);
    try {
      const found = await outreachDraftFindLinkedin(card.id);
      setFinding(found);
      if (found.state === "has_address") onChanged();
      else if (found.state !== "found" && found.message) setNote(found.message);
    } catch (failed) {
      setNote(isApiError(failed) ? failed.message : "The search didn't run. Open the card to paste the address.");
    } finally {
      setSearching(false);
    }
  };
  return (
    <div className="flex flex-col gap-1" onClick={(event) => event.stopPropagation()}>
      {finding?.state === "found" ? (
        <AddressSuggestion draftId={card.id} finding={finding} onSaved={onChanged} onRefused={() => { setFinding(null); onChanged(); }} />
      ) : (
        <Button size="xs" variant="secondary" loading={searching} onClick={() => void find()} className="w-fit">
          <UserSearch aria-hidden className="size-3" /> Find their LinkedIn
        </Button>
      )}
      {note ? <p className="text-xs text-fg-muted">{note}</p> : null}
    </div>
  );
}

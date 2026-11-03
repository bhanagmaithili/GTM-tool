import { useState } from "react";

import type { DraftCard } from "@/shared/api/generated/model";
import { chooseOutreachDraftFrom } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Select, toast } from "@/shared/ui";

/** The From on a card for a rep with more than one identity (spec 49.6). Rotation has already picked it; changing it is an override, for this card and the later emails to someone with no thread yet. */
export function FromPicker({ card, readOnly, onChanged }: { card: DraftCard; readOnly: boolean; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const choices = card.from_choices ?? [];
  if (choices.length < 2) return null;
  const current = card.sending_from?.inbox_id ?? "";
  const choose = async (inboxId: string) => {
    if (!inboxId || inboxId === current) return;
    setBusy(true);
    try {
      await chooseOutreachDraftFrom(card.id, { inbox_id: inboxId });
      toast.success("From changed", { description: "For this email, and the later ones to them until they've a thread." });
      onChanged();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The From didn't change");
    } finally {
      setBusy(false);
    }
  };
  return (
    <label data-tour="draft-from" className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-xs sm:justify-end">
      <span className="text-fg-muted">From</span>
      <Select aria-label="From" className="h-8 w-auto max-w-full min-w-0" value={current} disabled={readOnly || busy} onChange={(event) => void choose(event.target.value)}>
        {current ? null : <option value="">Choose an address</option>}
        {choices.map((choice) => (
          <option key={choice.inbox_id} value={choice.inbox_id}>
            {choice.email} · {choice.left_today} left today
          </option>
        ))}
      </Select>
    </label>
  );
}

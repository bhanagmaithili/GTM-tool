import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { safeLinkedIn } from "@/features/prospects/links";
import type { DraftCard } from "@/shared/api/generated/model";
import { Button, Tooltip, toast } from "@/shared/ui";
import { outreachDraftLinkedinOpened } from "@/shared/api/generated/outreach/outreach";

interface Props {
  card: DraftCard;
  /** The words as they stand in the box, saved or not. */
  words: string;
  /** Saves what's typed first. */
  before?: () => Promise<void>;
  /** The CRM knows it was opened: the card should be read again, so it says Waiting for LinkedIn. */
  onOpened?: () => void;
}

/**
 * Open link on a LinkedIn step (Rakesh, 5 Nov 2026): copies the message and opens the conversation we know, else their profile. The card then says
 * "Waiting for LinkedIn" until Watchtower confirms it was sent; it isn't approved or moved by this. Mark sent is still there when Watchtower can't see it.
 */
export function OpenLink({ card, words, before, onOpened }: Props) {
  const [busy, setBusy] = useState(false);
  // A message goes to the conversation the CRM has seen (Watchtower's monitor), else their profile, where the rep clicks Message. No compose link.
  const thread = card.channel === "linkedin_connect" ? null : safeLinkedIn(card.contact.thread_url);
  const profile = thread ?? safeLinkedIn(card.contact.linkedin_url);
  if (!profile) {
    return (
      <Tooltip content="There's no LinkedIn profile on file for them. Add it to their record first.">
        <span>
          <Button size="sm" disabled>
            Open link <ExternalLink aria-hidden className="size-3" />
          </Button>
        </span>
      </Tooltip>
    );
  }
  const go = async () => {
    // Both in the click itself, or the browser blocks the tab and the clipboard.
    const tab = window.open(profile, "_blank");
    if (tab) tab.opener = null;
    const copied = words.trim() && navigator.clipboard ? navigator.clipboard.writeText(words).then(() => true, () => false) : Promise.resolve(false);
    setBusy(true);
    try {
      await before?.();
      // Tell the CRM at once, so the card says Waiting for LinkedIn without a refresh; it can fail without hurting the tab that's open.
      await outreachDraftLinkedinOpened(card.id).then(() => onOpened?.(), () => undefined);
      const note = words.trim() ? "Paste it into LinkedIn and send it. Watchtower confirms it from your screen; if it isn't running, press Mark sent here." : "There's no note, so send the request without one, then press Mark sent here.";
      toast.success(!words.trim() || (await copied) ? "Their LinkedIn is open" : "Their LinkedIn is open. Copy the message by hand", { description: tab ? note : `${note} If no tab opened, allow pop-ups for the CRM.` });
    } catch {
      toast.error("Your edit didn't save. The message was copied as it is in the box.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Tooltip content="Copies the message and opens their LinkedIn. The card says Waiting for LinkedIn until Watchtower confirms it was sent.">
      <Button size="sm" data-tour="draft-open-link" disabled={busy} onClick={() => void go()}>
        Open link <ExternalLink aria-hidden className="size-3" />
      </Button>
    </Tooltip>
  );
}

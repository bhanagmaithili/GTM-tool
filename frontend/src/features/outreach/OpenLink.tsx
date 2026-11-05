import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { safeLinkedIn } from "@/features/prospects/links";
import type { DraftCard } from "@/shared/api/generated/model";
import { Button, Tooltip, toast } from "@/shared/ui";

interface Props {
  card: DraftCard;
  /** The words as they stand in the box, saved or not. */
  words: string;
  /** Saves what's typed first. */
  before?: () => Promise<void>;
}

/**
 * Open link on a LinkedIn step (Rakesh, 5 Nov 2026): copies the message and opens their profile, and changes nothing about the card.
 * It isn't approved, moved, or taken off Watchtower's queue. Mark sent, once it's gone, is what finishes it.
 */
export function OpenLink({ card, words, before }: Props) {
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
      const note = words.trim() ? "Paste it into LinkedIn and send it. Watchtower confirms it from your screen; if it isn't running, press Mark sent here." : "There's no note, so send the request without one, then press Mark sent here.";
      toast.success(!words.trim() || (await copied) ? "Their LinkedIn is open" : "Their LinkedIn is open. Copy the message by hand", { description: tab ? note : `${note} If no tab opened, allow pop-ups for the CRM.` });
    } catch {
      toast.error("Your edit didn't save. The message was copied as it is in the box.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Tooltip content="Copies the message and opens their LinkedIn. The card stays where it is until you press Mark sent.">
      <Button size="sm" data-tour="draft-open-link" disabled={busy} onClick={() => void go()}>
        Open link <ExternalLink aria-hidden className="size-3" />
      </Button>
    </Tooltip>
  );
}

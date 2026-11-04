import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { safeLinkedIn } from "@/features/prospects/links";
import type { DraftCard } from "@/shared/api/generated/model";
import { sendOutreachLinkedinByHand } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Tooltip, toast } from "@/shared/ui";

interface Props {
  card: DraftCard;
  /** The words as they stand in the box, saved or not. */
  words: string;
  /** Saves what's typed first. */
  before?: () => Promise<void>;
  onSent: () => void;
}

/**
 * Send manually on a LinkedIn step (4 Nov 2026): the message is copied and their profile opens, and Watchtower leaves this one to
 * the rep. A draft is approved as it stands; one waiting for Watchtower comes off its queue. Mark sent finishes it.
 */
export function SendLinkedInByHand({ card, words, before, onSent }: Props) {
  const [busy, setBusy] = useState(false);
  const profile = safeLinkedIn(card.contact.linkedin_url);
  if (!profile) {
    return (
      <Tooltip content="They have no LinkedIn profile on file. Add it to their record first.">
        <span>
          <Button size="sm" disabled>
            Send manually
          </Button>
        </span>
      </Tooltip>
    );
  }
  const go = async () => {
    // Both in the click itself, or the browser blocks the tab and the clipboard.
    const tab = window.open("about:blank", "_blank");
    const copied = navigator.clipboard ? navigator.clipboard.writeText(words).then(() => true, () => false) : Promise.resolve(false);
    setBusy(true);
    try {
      await before?.();
      await sendOutreachLinkedinByHand(card.id);
      if (tab) {
        tab.opener = null;
        tab.location.href = profile;
      } else {
        window.open(profile, "_blank", "noopener,noreferrer");
      }
      const note = words.trim() ? "Paste it into LinkedIn and send it, then press Mark sent here." : "There's no note, so send the request without one, then press Mark sent here.";
      toast.success((await copied) || !words.trim() ? "Their LinkedIn is open" : "Their LinkedIn is open. Copy the message by hand", { description: note });
      onSent();
    } catch (error) {
      tab?.close();
      toast.error(isApiError(error) ? error.message : "It couldn't be sent by hand");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Tooltip content="Copies the message and opens their LinkedIn. You send it there, and Watchtower doesn't.">
      <Button size="sm" data-tour="draft-send-linkedin-by-hand" disabled={busy} onClick={() => void go()}>
        Send manually <ExternalLink aria-hidden className="size-3" />
      </Button>
    </Tooltip>
  );
}

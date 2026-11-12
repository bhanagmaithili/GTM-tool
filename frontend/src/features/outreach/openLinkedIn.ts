import { safeLinkedIn } from "@/features/prospects/links";
import type { DraftCard } from "@/shared/api/generated/model";
import { outreachDraftLinkedinOpened } from "@/shared/api/generated/outreach/outreach";
import { toast } from "@/shared/ui";
import { expectInWatchtower } from "./loop/expectInWatchtower";

/**
 * Opens their LinkedIn in a new tab and copies the words, then tells the CRM it was opened (the card says Waiting for Watchtower to confirm). Shared by Open link and by Approve and send
 * yourself, which approves first and then does this: it only works close to the click (the browser allows a new tab and the clipboard for a few seconds after it).
 */
export async function openTheirLinkedIn(card: DraftCard, words: string, onOpened?: () => void): Promise<boolean> {
  const thread = card.channel === "linkedin_connect" ? null : safeLinkedIn(card.contact.thread_url);
  const profile = thread ?? safeLinkedIn(card.contact.linkedin_url);
  if (!profile) {
    toast.error("They have no LinkedIn address on file. Add it, then use Open link.");
    return false;
  }
  const tab = window.open(profile, "_blank");
  if (tab) tab.opener = null;
  const copied = words.trim() && navigator.clipboard ? navigator.clipboard.writeText(words).then(() => true, () => false) : Promise.resolve(false);
  void expectInWatchtower(card); // best effort: never holds this up
  await outreachDraftLinkedinOpened(card.id).then(() => onOpened?.(), () => undefined);
  const note = words.trim() ? "Paste it into LinkedIn and send it. Watchtower confirms it from your screen; if it isn't running, press Mark sent here." : "There's no note, so send the request without one, then press Mark sent here.";
  toast.success(!words.trim() || (await copied) ? "Approved. Their LinkedIn is open" : "Approved. Their LinkedIn is open. Copy the message by hand", { description: tab ? note : `${note} If no tab opened, allow pop-ups for the CRM.` });
  return true;
}

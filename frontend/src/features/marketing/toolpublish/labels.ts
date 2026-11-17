import type { TagColor } from "@/shared/ui";

/** Each button is named by what it DOES, never just "Post": the slot says which tool, the action says what happens. The API's own label is the fallback. */
const EFFECT: Record<string, Record<string, string>> = {
  "marketing.social_publish": { post: "Post to LinkedIn now" },
  "marketing.email_publish": { test: "Send a test to the internal address" },
  "marketing.mail_draft": {},
};

export function effectLabel(slot: string | null | undefined, action: string, apiLabel: string): string {
  if (action === "retry") return "Try again";
  return (slot ? EFFECT[slot]?.[action] : undefined) ?? apiLabel;
}

/** The state chip: what it is called in the tool comes from the API (`words`); only the colour is ours. */
export const STATE_COLOR: Record<string, TagColor> = { none: "gray", ready: "blue", staged: "teal", live: "green", failed: "red" };

/** What each slot is, in words an admin reads next to its switch. */
export const SLOT_NOTE: Record<string, string> = {
  "marketing.social_publish": "LinkedIn posts: an approved post waits for its owner's click on Post to LinkedIn now.",
  "marketing.email_publish": "Brevo newsletters: an approved issue becomes a draft in Brevo; a person sends it there. Tests go only to the internal address.",
  "marketing.mail_draft": "Gmail drafts: an approved pitch becomes a draft in its author's Gmail; the author sends it from there.",
};

export const SEND_CONFIRM = "External sends are held until Rakesh approves. Turn this on only after his word. Keys stay in Settings > Integrations.";

export const DETAIL_LABEL: Record<string, string> = { to: "Who it is to", subject: "Subject line" };

/** The website (Framer) slot: a page goes to Framer as a DRAFT and a person makes it live there. */
export const FRAMER_SLOT = "marketing.framer_publish";
SLOT_NOTE[FRAMER_SLOT] =
  "Website pages (Framer): an approved page becomes a DRAFT item in the Pillar pages collection. A person makes it live in Framer; the CRM sees it go live by itself and marks the piece Posted. Live page base is the address the page will have, for example https://www.beacon.li/pillar/. Staging base is optional.";

/** Words for the slots whose switch is not about sending anything outside; the generic text is the fallback. */
export const SLOT_CONFIRM: Record<string, string> = {
  [FRAMER_SLOT]: "Pages go to Framer as drafts only; a person makes them live there. Turn this on only after Rakesh's word, with the Framer key saved in Settings > Integrations.",
};

/** What the tool told us that is only for the program (ids, what was sent): never shown as a line of its own. */
export const HIDDEN_DETAILS = new Set(["collection_id", "sent_title", "sent_slug", "framer", "faq", "faq_note", "staging_url", "staging_words", "live_seen_by_check"]);

export const FRAMER_STATUS: Record<string, string> = {
  draft: "A draft in Framer: open it there.",
  "edited in Framer": "Edited in Framer. Sending it again from here overwrites the Framer copy.",
  "waiting for the site": "Not a draft in Framer any more, but the page is not up on the website yet. The CRM looks again every hour.",
  live: "Live on the website.",
};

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

export const DETAIL_LABEL: Record<string, string> = { to: "Who it is to", subject: "Subject line", competitor: "Competitor", youtube_link: "YouTube link" };

/** The website (Framer) slot: a page goes to Framer as a DRAFT and a person makes it live there. */
export const FRAMER_SLOT = "marketing.framer_publish";
/** One slot per Framer channel (its own switch and settings). */
export const FRAMER_SLOTS = [FRAMER_SLOT, "marketing.framer_comparison", "marketing.framer_articles", "marketing.framer_account_pages"];
export const isFramer = (slot: string | null | undefined) => FRAMER_SLOTS.includes(slot ?? "");
const FRAMER_NOTE = (collection: string, example: string) =>
  `Website pages (Framer, ${collection}): an approved piece becomes a DRAFT item in the ${collection} collection. A person makes it live in Framer; the CRM sees it go live by itself and marks the piece Posted. Live page base is the address the page will have, for example ${example}. Staging base is optional.`;
SLOT_NOTE[FRAMER_SLOT] = FRAMER_NOTE("Pillar pages", "https://www.beacon.li/pillar/");
SLOT_NOTE["marketing.framer_comparison"] = FRAMER_NOTE("Comparison pages", "https://www.beacon.li/compare/");
SLOT_NOTE["marketing.framer_account_pages"] = FRAMER_NOTE("Account pages", "https://www.beacon.li/accounts/");
SLOT_NOTE["marketing.framer_articles"] = FRAMER_NOTE("Blog articles: the existing Articles collection, never its other items", "https://www.beacon.li/blog/");

/** Words for the slots whose switch is not about sending anything outside; the generic text is the fallback. */
const FRAMER_CONFIRM = "Pages go to Framer as drafts only; a person makes them live there. Turn this on only after Rakesh's word, with the Framer key saved in Settings > Integrations.";
export const SLOT_CONFIRM: Record<string, string> = Object.fromEntries(FRAMER_SLOTS.map((slot) => [slot, FRAMER_CONFIRM]));

/** What the tool told us that is only for the program (ids, what was sent): never shown as a line of its own. */
export const HIDDEN_DETAILS = new Set(["collection_id", "sent_title", "sent_slug", "framer", "faq", "faq_note", "staging_url", "staging_words", "live_seen_by_check", "campaign_url", "updated_at", "research_notes", "crm_id", "external_id", "item_id"]);

export const FRAMER_STATUS: Record<string, string> = {
  draft: "A draft in Framer: open it there.",
  "edited in Framer": "Edited in Framer. Sending it again from here overwrites the Framer copy.",
  "waiting for the site": "Not a draft in Framer any more, but the page is not up on the website yet. The CRM looks again every hour.",
  live: "Live on the website.",
};

/** The example address in the "Where it was posted" box, by what the piece is: a video goes on YouTube, a LinkedIn post on LinkedIn. */
export function postedPlaceholder(piece: { kind?: string | null; channel?: string | null }): string {
  if (piece.kind === "video" || /youtube/i.test(piece.channel ?? "")) return "https://www.youtube.com/watch?v=...";
  if (/linkedin/i.test(piece.channel ?? "")) return "https://www.linkedin.com/posts/...";
  return "https://...";
}

/** Two lines that say the same thing, ignoring case, spaces and the closing full stop. */
export const sameWords = (a: string, b: string) => !!a && !!b && a.trim().replace(/\.$/, "").toLowerCase() === b.trim().replace(/\.$/, "").toLowerCase();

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

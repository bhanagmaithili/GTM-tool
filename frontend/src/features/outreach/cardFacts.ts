import type { AddressFinding, DraftCard } from "@/shared/api/generated/model";

/** The suggestion this card already carries (kept for the prospect, so every card of theirs shows the same Accept or Reject), as a finding. */
export const keptFinding = (card: DraftCard): AddressFinding | null =>
  card.address_hint?.url && card.address_hint.suggestion_id ? { state: "found", suggestion_id: card.address_hint.suggestion_id, url: card.address_hint.url, via: (card.address_hint.via as AddressFinding["via"]) ?? "none", name: card.contact.name ?? "", company: card.account?.name ?? "" } : null;

/** A LinkedIn step with no address to open: no profile and no conversation on file. */
export const lacksAddress = (card: DraftCard): boolean => (card.channel === "linkedin_connect" || card.channel === "linkedin_message") && !card.contact.linkedin_url && !card.contact.thread_url;

export const isLinkedIn = (channel: string) => channel === "linkedin_connect" || channel === "linkedin_message" || channel === "reply_linkedin";
export const typing = (target: EventTarget | null) => target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));

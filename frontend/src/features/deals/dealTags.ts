// Tags the CRM sets and clears itself (a marketing lead marked junk, the cards' activity marks). A rep's edit never offers, adds or removes them.
export const CRM_TAGS = new Set(["junk_marketing_lead", "engaged", "gone_quiet", "chasing", "cooling"]);
export const MAX_TAG = 40;

/** A typed tag, tidied; an existing tag spelled differently only in case keeps the existing spelling. */
export function tagFromText(text: string, known: string[]): string | null {
  const tidy = text.replace(/\s+/g, " ").trim().slice(0, MAX_TAG);
  if (!tidy || CRM_TAGS.has(tidy.toLowerCase().replace(/ /g, "_"))) return null;
  return known.find((tag) => tag.toLowerCase() === tidy.toLowerCase()) ?? tidy;
}

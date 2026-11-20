/** Step 2 of Make live, "Open where to post": one link per kind of piece, from this constant map (no setting, no call to any service). A destination whose exact editor address is not public is the tool's own site, and the note says so. */
export interface PostLink {
  label: string;
  url: string;
  /** Not the editor itself: the tool's general site, because the exact page can't be known from here. */
  generic: boolean;
  note: string;
}

export const G2_EDITOR: PostLink = { label: "Open the G2 listing editor", url: "https://my.g2.com/", generic: true, note: "Opens G2's seller sign-in. Pick the product listing there." };
export const CAPTERRA_EDITOR: PostLink = { label: "Open the Capterra listing editor", url: "https://vendors.capterra.com/", generic: true, note: "Opens Capterra's vendor portal. Pick the product listing there." };
export const FRAMER_PROJECT: PostLink = { label: "Open the Framer project", url: "https://framer.com/projects/", generic: true, note: "Opens your Framer projects. Pick the website project there." };
export const LINKEDIN_COMPOSER: PostLink = { label: "Open the LinkedIn post box", url: "https://www.linkedin.com/feed/?shareActive=true", generic: false, note: "" };
export const BREVO_CAMPAIGN: PostLink = { label: "Open Brevo campaigns", url: "https://app.brevo.com/marketing-campaign/listing", generic: true, note: "Opens the Brevo campaign list. Open the newsletter there." };

const WEBSITE = new Set(["page", "article", "comparison_page", "case_study"]);

/** Where this piece is posted by hand. null when the kind has no known place (the step then reads "No link for this kind"). */
export function postLinkFor(piece: { kind: string; channel?: string | null }): PostLink | null {
  const channel = (piece.channel ?? "").toLowerCase();
  if (piece.kind === "newsletter") return BREVO_CAMPAIGN;
  if (piece.kind === "post" || piece.kind === "founder_post") return LINKEDIN_COMPOSER;
  if (piece.kind === "listing") return /capterra/.test(channel) ? CAPTERRA_EDITOR : G2_EDITOR;
  if (WEBSITE.has(piece.kind)) return FRAMER_PROJECT;
  return null;
}

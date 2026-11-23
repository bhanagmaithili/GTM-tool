import type { TagColor } from "@/shared/ui";

export const KINDS = [
  { value: "post", label: "Post" },
  { value: "newsletter", label: "Newsletter" },
  { value: "page", label: "Page" },
  { value: "article", label: "Article" },
  { value: "case_study", label: "Case study" },
  { value: "ad_copy", label: "Ad copy" },
  { value: "budget_move", label: "Ad budget move" },
  { value: "video", label: "Video" },
  { value: "webinar", label: "Webinar" },
  { value: "share_kit", label: "Share kit" },
  { value: "pitch", label: "Pitch" },
  { value: "message", label: "Message" },
  { value: "listing", label: "Listing" },
  { value: "site_fix", label: "Website fix" },
  { value: "account_page", label: "Account page" },
  { value: "email_template", label: "Email template" },
  { value: "review_ask", label: "Review ask" },
  { value: "advocacy_ask", label: "Advocacy ask" },
  { value: "briefing", label: "Analyst or PR briefing" },
  { value: "comparison_page", label: "Comparison page" },
  { value: "founder_post", label: "Founder or leader post" },
  { value: "other", label: "Other" },
] as const;

export const STATUS: Record<string, { label: string; color: TagColor }> = {
  draft: { label: "Draft", color: "gray" },
  in_review: { label: "In review", color: "blue" },
  sent_back: { label: "Sent back", color: "amber" },
  approved: { label: "Approved", color: "green" },
  posted: { label: "Posted", color: "teal" },
};

/** Where a page, article or comparison page is with the website (the publish step). "none" and live are shown by the piece's status; the rest are shown as a tag on the piece and the list. */
export const PUBLISH_STATE: Record<string, { label: string; color: TagColor; text: string }> = {
  publishing: { label: "Going to staging", color: "blue", text: "It is being put on the website staging area." },
  staged: { label: "On staging", color: "teal", text: "A copy is on the website staging area. A team member deploys it in Framer; the CRM marks it posted when the website shows it live." },
  edited: { label: "Staged copy edited", color: "amber", text: "The staged copy was changed on the website since it was sent. Check it, then send it again, or deploy it as it is." },
  removed: { label: "Staged copy removed", color: "red", text: "The staged copy is no longer on the website. Send it again to put it back on staging." },
  failed: { label: "Website step failed", color: "red", text: "The website step failed. It can be sent again." },
  live: { label: "Live on the website", color: "green", text: "The website shows it live." },
};

const EXTRA_KINDS: Record<string, string> = { fact_new: "New approved fact", fact_edit: "Change to an approved fact", permission_change: "Change to a client permission" };
export const kindLabel = (value: string) => KINDS.find((kind) => kind.value === value)?.label ?? EXTRA_KINDS[value] ?? value;

export const EVENT_TEXT: Record<string, string> = {
  created: "started the draft",
  edited: "changed the draft",
  comment: "commented",
  comment_resolved: "resolved a comment",
  submitted: "sent it for review",
  sent_back: "sent it back",
  step_approved: "approved a step",
  stage_approved: "approved the first stage",
  approved: "approved it",
  approved_by_link: "approved it from a link",
  link_made: "made an approval link",
  posted: "marked it as posted",
  publish_details: "changed the website details",
  brevo_draft: "made or updated the Brevo draft (not sent)",
  publish_sent: "sent it to the website staging area",
  resolved_by_audit: "closed it: the audit no longer finds the problem",
};

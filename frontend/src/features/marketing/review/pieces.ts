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

export const kindLabel = (value: string) => KINDS.find((kind) => kind.value === value)?.label ?? value;

export const EVENT_TEXT: Record<string, string> = {
  created: "started the draft",
  edited: "changed the draft",
  comment: "commented",
  submitted: "sent it for review",
  sent_back: "sent it back",
  step_approved: "approved a step",
  approved: "approved it",
  approved_by_link: "approved it from a link",
  link_made: "made an approval link",
  posted: "marked it as posted",
};

import type { TagColor } from "@/shared/ui";

export const KINDS = [
  { value: "post", label: "Post" },
  { value: "newsletter", label: "Newsletter" },
  { value: "page", label: "Page" },
  { value: "case_study", label: "Case study" },
  { value: "ad_copy", label: "Ad copy" },
  { value: "review_ask", label: "Review ask" },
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
  approved: "approved it",
};

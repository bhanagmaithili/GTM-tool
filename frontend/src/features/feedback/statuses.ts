import type { FeedbackEditCategory, FeedbackItemStage, GetFeedbackTab } from "@/shared/api/generated/model";
import type { TagColor } from "@/shared/ui";

export const TABS: { key: GetFeedbackTab; label: string }[] = [
  { key: "review", label: "Review" },
  { key: "roadmap", label: "Roadmap" },
  { key: "ready", label: "Ready for development" },
  { key: "live", label: "Live" },
  { key: "closed", label: "Ignored and duplicates" },
];

export const STAGE: Record<FeedbackItemStage, { label: string; color: TagColor }> = {
  review: { label: "In review", color: "gray" },
  roadmap: { label: "On the roadmap", color: "blue" },
  waiting_approval: { label: "Waiting for approval", color: "amber" },
  ready: { label: "Ready for development", color: "purple" },
  building: { label: "Being built", color: "purple" },
  built: { label: "Built, waiting for deploy", color: "teal" },
  live: { label: "Live", color: "green" },
  ignored: { label: "Ignored", color: "gray" },
  duplicate: { label: "Duplicate", color: "gray" },
};

export const CATEGORIES: { value: Exclude<FeedbackEditCategory, null>; label: string; color: TagColor }[] = [
  { value: "bug", label: "Bug", color: "red" },
  { value: "enhancement", label: "Enhancement", color: "blue" },
  { value: "feature_request", label: "Feature request", color: "purple" },
];

const EDITABLE: FeedbackItemStage[] = ["review", "roadmap", "waiting_approval"];

export function canEdit(stage: FeedbackItemStage): boolean {
  return EDITABLE.includes(stage);
}

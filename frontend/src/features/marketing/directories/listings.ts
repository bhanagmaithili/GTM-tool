import type { TagColor } from "@/shared/ui";

export const STATUSES: { value: string; label: string; color: TagColor }[] = [
  { value: "not_listed", label: "Not listed", color: "gray" },
  { value: "drafting", label: "Drafting", color: "blue" },
  { value: "in_review", label: "In review", color: "amber" },
  { value: "posted", label: "Posted", color: "green" },
  { value: "live_checked_failed", label: "Live check failed", color: "red" },
];

export const SIDES = [
  { value: "marketing", label: "Marketing" },
  { value: "partnerships", label: "Partnerships" },
  { value: "both", label: "Both" },
] as const;

export const statusOf = (value: string) => STATUSES.find((status) => status.value === value) ?? { value, label: value, color: "gray" as TagColor };
export const sideLabel = (value: string) => SIDES.find((side) => side.value === value)?.label ?? value;
export const isWebLink = (value: string) => /^https?:\/\/\S+$/.test(value.trim());

import type { TagColor } from "@/shared/ui";

export const PLATFORMS = [
  { value: "reddit", label: "Reddit" },
  { value: "slack", label: "Slack" },
  { value: "linkedin", label: "LinkedIn" },
  { value: "forum", label: "Forum" },
  { value: "other", label: "Other" },
] as const;

export const STATUS: Record<string, { label: string; color: TagColor }> = {
  new: { label: "To answer", color: "blue" },
  answered: { label: "Answered", color: "green" },
  skipped: { label: "Skipped", color: "gray" },
};

export const platformLabel = (value: string) => PLATFORMS.find((platform) => platform.value === value)?.label ?? value;

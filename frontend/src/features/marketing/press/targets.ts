import type { TagColor } from "@/shared/ui";

export const KINDS = [
  { value: "analyst", label: "Analyst" },
  { value: "journalist", label: "Journalist" },
  { value: "podcast_host", label: "Podcast host" },
  { value: "other", label: "Other" },
] as const;

export const STATUSES: { value: string; label: string; color: TagColor }[] = [
  { value: "to_pitch", label: "To pitch", color: "blue" },
  { value: "pitched", label: "Pitched", color: "amber" },
  { value: "replied", label: "Replied", color: "purple" },
  { value: "briefing_booked", label: "Briefing booked", color: "purple" },
  { value: "covered", label: "Covered", color: "green" },
  { value: "not_now", label: "Not now", color: "gray" },
];

export const kindLabel = (value: string) => KINDS.find((kind) => kind.value === value)?.label ?? value;
export const statusInfo = (value: string) => STATUSES.find((status) => status.value === value) ?? { value, label: value, color: "gray" as TagColor };

import type { TagColor } from "@/shared/ui";

export const KINDS = [
  { value: "go_live", label: "Go-live" },
  { value: "milestone", label: "Milestone" },
  { value: "renewal", label: "Renewal" },
] as const;

export const PLAY_STATUS: Record<string, { label: string; color: TagColor }> = {
  proposed: { label: "To decide", color: "amber" },
  accepted: { label: "Accepted", color: "green" },
  declined: { label: "Declined", color: "gray" },
};

export const kindLabel = (value: string) => KINDS.find((kind) => kind.value === value)?.label ?? value;

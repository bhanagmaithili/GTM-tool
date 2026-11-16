import type { TagColor } from "@/shared/ui";

export const KINDS = [
  { value: "number", label: "Number" },
  { value: "claim", label: "Claim" },
  { value: "quote", label: "Quote" },
  { value: "date", label: "Date" },
  { value: "other", label: "Other" },
] as const;

export const STATUS: Record<string, { label: string; color: TagColor }> = {
  draft: { label: "Waiting for approval", color: "blue" },
  approved: { label: "Approved", color: "green" },
  expired: { label: "Expired", color: "amber" },
  retired: { label: "Retired", color: "gray" },
};

export const kindLabel = (value: string) => KINDS.find((kind) => kind.value === value)?.label ?? value;

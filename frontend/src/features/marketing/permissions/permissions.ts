import type { TagColor } from "@/shared/ui";

export const KINDS = [
  { value: "quote", label: "Quote" },
  { value: "logo", label: "Logo" },
  { value: "case_study", label: "Case study" },
  { value: "reference", label: "Reference" },
  { value: "other", label: "Other" },
] as const;

export const STATUS: Record<string, { label: string; color: TagColor }> = {
  requested: { label: "Asked", color: "blue" },
  granted: { label: "Granted", color: "green" },
  expired: { label: "Expired", color: "amber" },
  declined: { label: "Declined", color: "red" },
  withdrawn: { label: "Withdrawn", color: "gray" },
};

export const RECORDED = ["requested", "granted", "declined", "withdrawn"] as const;

export const kindLabel = (value: string) => KINDS.find((kind) => kind.value === value)?.label ?? value;

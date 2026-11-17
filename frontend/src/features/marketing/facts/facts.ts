import type { TagColor } from "@/shared/ui";

export const KINDS = [
  { value: "number", label: "Number" },
  { value: "claim", label: "Claim" },
  { value: "quote", label: "Quote" },
  { value: "date", label: "Date" },
  { value: "other", label: "Other" },
] as const;

export const STATUS: Record<string, { label: string; color: TagColor }> = {
  draft: { label: "Waiting for approval", color: "amber" },
  approved: { label: "Approved", color: "green" },
  expired: { label: "Expired", color: "red" },
  retired: { label: "Retired", color: "gray" },
};

export const kindLabel = (value: string) => KINDS.find((kind) => kind.value === value)?.label ?? value;

/** A source is opened in a new tab: only web links are ever made clickable (never javascript: or data:). */
export const webLink = (url: string | null | undefined): string | null => (url && /^https?:\/\/\S+$/i.test(url.trim()) ? url.trim() : null);

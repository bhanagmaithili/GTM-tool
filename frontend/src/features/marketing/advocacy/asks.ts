import type { TagColor } from "@/shared/ui";

export const KINDS = [
  { value: "review", label: "Review" },
  { value: "case_study", label: "Case study" },
  { value: "reference", label: "Reference" },
  { value: "referral", label: "Referral" },
  { value: "quote", label: "Quote" },
  { value: "logo", label: "Logo" },
  { value: "other", label: "Other" },
] as const;

export const STATUS: Record<string, { label: string; color: TagColor }> = {
  asked: { label: "Asked", color: "blue" },
  agreed: { label: "Agreed", color: "green" },
  declined: { label: "Declined", color: "red" },
  no_response: { label: "No answer", color: "amber" },
  done: { label: "Done", color: "teal" },
};

/** Where an open ask can go next, as the server allows it. */
export const NEXT: Record<string, { value: "agreed" | "declined" | "no_response" | "done"; label: string }[]> = {
  asked: [
    { value: "agreed", label: "They agreed" },
    { value: "declined", label: "They declined" },
    { value: "no_response", label: "No answer" },
  ],
  no_response: [
    { value: "agreed", label: "They agreed" },
    { value: "declined", label: "They declined" },
  ],
  agreed: [{ value: "done", label: "Mark done" }],
};

export const kindLabel = (value: string) => KINDS.find((kind) => kind.value === value)?.label ?? value;

import type { BadgeTone } from "@/shared/ui";

/** Badge colours carry one meaning everywhere an account appears. */
export function tierTone(tier: string | null | undefined): BadgeTone {
  switch (tier) {
    case "hot":
      return "danger";
    case "warm":
      return "warning";
    case "monitor":
      return "info";
    default:
      return "neutral";
  }
}

export function statusTone(status: string | null | undefined): BadgeTone {
  switch (status) {
    case "meeting_booked":
    case "meeting_done":
    case "in_pipeline":
      return "success";
    case "in_progress":
      return "accent";
    case "not_a_fit":
    case "dnd":
      return "danger";
    case "reach_out_later":
      return "warning";
    default:
      return "neutral";
  }
}

export const PARKED_STATUSES = new Set(["not_a_fit", "dnd"]);
export const REASON_REQUIRED_STATUSES = new Set(["not_a_fit", "reach_out_later", "dnd"]);
export const REASON_MIN_LENGTH = 5;

export function labelFor(options: { value: string; label: string }[] | undefined, value: string | null | undefined) {
  if (!value) return null;
  return options?.find((option) => option.value === value)?.label ?? value;
}

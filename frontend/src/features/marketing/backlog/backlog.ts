import type { TagColor } from "@/shared/ui";
import type { BacklogStatus, Counters } from "./backlogApi";

export const STATUS: Record<BacklogStatus, { label: string; color: TagColor }> = {
  suggested: { label: "Suggested", color: "blue" },
  accepted: { label: "Accepted", color: "green" },
  scheduled: { label: "Scheduled", color: "amber" },
  done: { label: "Done", color: "gray" },
  rejected: { label: "Rejected", color: "red" },
};

export const FILTERS = [
  { value: "suggested", label: "Suggested" },
  { value: "accepted", label: "Accepted" },
  { value: "scheduled", label: "Scheduled" },
  { value: "done", label: "Done" },
  { value: "rejected", label: "Rejected" },
] as const;

/** "5 of 8 suggestions accepted (63%)", or nothing to say yet. */
export function acceptedLine(c: Counters): string {
  const decided = c.ever_accepted + c.ever_rejected;
  if (!decided || c.accept_rate === null) return "No suggestion decided yet";
  return `${c.ever_accepted} of ${decided} suggestions accepted (${Math.round(c.accept_rate * 100)}%)`;
}

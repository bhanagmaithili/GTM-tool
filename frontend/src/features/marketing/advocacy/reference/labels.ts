import type { ReferenceStatus } from "@/features/advocacy/referenceApi";

/** How a request's status reads to the person who made it. */
export const REQUEST_STATUS: Record<ReferenceStatus, string> = {
  asking_agent: "Finding candidates",
  proposed: "Pick a customer",
  waiting_owner: "Waiting for the account owner",
  approved: "Approved: arrange the call",
  declined: "Declined",
  call_given: "Call given",
  cancelled: "Cancelled",
};

/** Tags typed as "a, b, c" become a clean list (at most 20), and back. */
export const parseTags = (text: string): string[] => [...new Set(text.split(",").map((tag) => tag.trim()).filter(Boolean))].slice(0, 20);
export const tagsText = (tags: string[]): string => tags.join(", ");

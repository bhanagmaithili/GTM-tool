import type { TagColor } from "@/shared/ui";

export const STATUS: Record<string, { label: string; color: TagColor }> = {
  draft: { label: "Waiting for approval", color: "amber" },
  approved: { label: "Approved", color: "green" },
  expired: { label: "Expired", color: "red" },
  retired: { label: "Retired", color: "gray" },
};

export const VERB: Record<string, string> = { created: "added it", changed: "changed it", approved: "approved it", reopened: "sent it back for approval", retired: "retired it" };

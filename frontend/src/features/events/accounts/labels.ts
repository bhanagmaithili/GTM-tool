import type { BadgeTone } from "@/shared/ui";

/** The five groups an account can fall in for one event, in the order the chips show them. */
export const GROUPS = ["new_to_beacon", "already_prospected", "active_deal", "existing_customer", "not_attending_but_should"] as const;
export type GroupKey = (typeof GROUPS)[number];

export const GROUP_LABEL: Record<GroupKey, string> = {
  new_to_beacon: "New to Beacon",
  already_prospected: "Already prospected",
  active_deal: "Active deal",
  existing_customer: "Existing customer",
  not_attending_but_should: "Not attending but should",
};

export const GROUP_TONE: Record<GroupKey, BadgeTone> = {
  new_to_beacon: "info",
  already_prospected: "neutral",
  active_deal: "warning",
  existing_customer: "success",
  not_attending_but_should: "danger",
};

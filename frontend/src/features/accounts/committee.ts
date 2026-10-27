import type { Criteria } from "@/features/prospects/PeopleCriteria";
import type { AccountEngagement, CommitteeRole } from "@/shared/api/generated/model";

// Where to start looking for someone in a buying role the account is missing.
// Only a starting search: the rep edits it in the sheet, and searching is free.
const ROLE_SEARCH: Record<string, Partial<Criteria>> = {
  economic_buyer: { seniorities: ["c_suite", "vp"], titles: ["Chief Customer Officer", "COO", "VP Professional Services", "VP Customer Success"] },
  champion: { seniorities: ["head", "director"], titles: ["Professional Services", "Implementation", "Onboarding", "Customer Success"] },
  technical_evaluator: { titles: ["IT", "Enterprise Applications", "Solutions Architect", "Engineering"] },
};

export function roleSearch(role: Pick<CommitteeRole, "persona" | "label">): Partial<Criteria> {
  return ROLE_SEARCH[role.persona] ?? { keywords: role.label };
}

/** The named buying roles (not "unknown"), and how many have someone in them. */
export function coverage(engagement: Pick<AccountEngagement, "committee" | "missing_roles">) {
  const roles = engagement.committee.filter((role) => role.persona !== "unknown");
  return { covered: roles.length - engagement.missing_roles.length, total: roles.length };
}

const CHANNEL: Record<string, [string, string]> = {
  call: ["call", "calls"],
  email: ["email", "emails"],
  linkedin: ["LinkedIn touch", "LinkedIn touches"],
  meeting: ["meeting", "meetings"],
  whatsapp: ["WhatsApp", "WhatsApps"],
};

/** "4 calls · 2 emails" */
export function touchSummary(counts: { channel: string; count: number }[]): string {
  return counts.map(({ channel, count }) => `${count} ${(CHANNEL[channel] ?? [channel, channel])[count === 1 ? 0 : 1]}`).join(" · ");
}

export function channelName(channel: string): string {
  return (CHANNEL[channel] ?? [channel])[0];
}

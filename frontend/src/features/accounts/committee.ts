import type { Criteria } from "@/features/prospects/PeopleCriteria";
import type { AccountEngagement, CommitteeMember, CommitteeRole } from "@/shared/api/generated/model";
import { formatNumber, formatRelative } from "@/shared/lib/format";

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

/** "3 from us · 1 from them · 2 days ago"; null for someone nobody on either side has touched. */
export function memberTouches(member: Pick<CommitteeMember, "rep_touches" | "responses" | "last_touch_at">, now: Date = new Date()): string | null {
  if (!member.rep_touches && !member.responses) return null;
  return [`${formatNumber(member.rep_touches)} from us`, `${formatNumber(member.responses)} from them`, formatRelative(member.last_touch_at, now)].join(" · ");
}

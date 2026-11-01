import type { AccountEngagement, CommitteeMember, CommitteeRole } from "@/shared/api/generated/model";
import { formatNumber, formatRelative } from "@/shared/lib/format";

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

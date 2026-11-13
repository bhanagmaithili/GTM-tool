import type { AccountListItem, AccountOutreach, AccountOutreachStatus } from "@/shared/api/generated/model";

export type OutreachStatus = AccountOutreachStatus;
/** The list can also ask for accounts with no campaign to start: never enrolled, and not parked, held or on a live deal (10 Nov 2026). */
export type OutreachFilter = OutreachStatus | "idle" | "people_free";

export const OUTREACH_FILTERS: { value: OutreachFilter; label: string }[] = [
  { value: "late", label: "Late" },
  { value: "on_time", label: "On time" },
  { value: "not_started", label: "Not started" },
  { value: "finished", label: "Finished" },
  { value: "none", label: "No campaign" },
  { value: "idle", label: "No campaign to start" },
  { value: "people_free", label: "At least 1 person not in a campaign" },
];

export type SetAside = "do_not_target" | "review_later";

export const SET_ASIDE_FILTERS: { value: SetAside; label: string }[] = [
  { value: "do_not_target", label: "Do Not Target" },
  { value: "review_later", label: "Review later" },
];

export function outreachOf(account: AccountListItem): AccountOutreach | null {
  return account.outreach ?? null;
}

/** The word a row leads with. */
export function outreachWord(outreach: AccountOutreach): string {
  if (outreach.status === "late") return `${outreach.late} late`;
  return OUTREACH_FILTERS.find((filter) => filter.value === outreach.status)?.label ?? "";
}

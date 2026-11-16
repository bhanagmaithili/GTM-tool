import type { EventReviewGroup } from "@/shared/api/generated/model";
import type { BadgeTone } from "@/shared/ui";

import { humanise } from "../logistics/shared";

/** How a company was found in the CRM, in plain words. */
const MATCH_LABEL: Record<string, string> = {
  domain: "Matched by domain",
  name: "Matched by name",
  manual: "Linked by a person",
  near: "Possible match: confirm",
  none: "Not in the CRM",
};
export const matchLabel = (kind: string | null | undefined): string => (kind ? (MATCH_LABEL[kind] ?? humanise(kind)) : "");

const DANGER = new Set(["do_not_contact", "do_not_disturb", "partner_only", "set_aside", "on_hold", "unsubscribed"]);
const GOOD = new Set(["customer", "existing_customer", "closed_won"]);

export interface CrmState { label: string; tone: BadgeTone; detail?: string }

/** A company's standing in the CRM as one badge: flagged states (do not contact, partner only) read as danger, a customer as success. */
export function crmState(item: { deal_stage?: string | null; deal_owner?: { name: string } | null; status?: string | null }): CrmState {
  if (item.status && DANGER.has(item.status)) return { label: humanise(item.status), tone: "danger", detail: item.deal_stage ? `Deal at ${humanise(item.deal_stage).toLowerCase()}` : undefined };
  if (item.deal_stage) return { label: `Deal at ${humanise(item.deal_stage).toLowerCase()}`, tone: "warning", detail: item.deal_owner ? `Owner ${item.deal_owner.name}` : undefined };
  if (item.status) return { label: humanise(item.status), tone: GOOD.has(item.status) ? "success" : item.status === "in_sequence" ? "info" : "neutral" };
  return { label: "Nothing yet", tone: "neutral" };
}

/** "12 waiting · 9 can be approved together · 3 need a look": the counts for one group, as the review queue and the bulk button use them. */
export function groupCounts(group: EventReviewGroup): string {
  return `${group.pending} waiting · ${group.eligible} can be approved together · ${group.flagged} need a look`;
}

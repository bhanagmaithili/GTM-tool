import type { InboxItem } from "@/shared/api/generated/model";
import { workingIn } from "@/shared/session/workspace";
import { dealHref } from "./rowText";

/** The marketing leads list (Accounts, Marketing source) on the leads with no AE and no SDR: what the "no SDR yet" notice counts. */
export const UNASSIGNED_LEADS = "/accounts?origin=marketing&mine=0&ae=__unassigned__&sdr=__unassigned__";
/** The marketing leads nobody has touched yet: what "waiting on sales" counts, by the Hand-off list's own rule. */
export const UNTOUCHED_LEADS = "/accounts?origin=marketing&mine=0&touched=never";

const UUID = "[0-9a-f-]{36}";

/** An account's page in the workspace the day is in: a Partnerships day opens the partner account, not the Sales one (R5.1). */
export function accountHref(id: string): string {
  return workingIn() === "partner" ? `/partners/accounts/${id}` : `/accounts/${id}`;
}

/** The bells that are about where a deal's cycle stands: they open the deal on its Deal cycle tab, like the queue's own deal rows. */
const CYCLE_BELLS = new Set(["deal_cycle_reminder", "deal_notes_missing", "deal_update_asked", "meeting_follow_up_missing"]);

/** Links that older bells still carry in their payload, mapped to where the same thing lives now. */
const LEGACY: [RegExp, string][] = [
  // Before 19 Nov the "no SDR yet" notice opened the Marketing dashboard (analytics); the list it counts is the marketing leads list.
  [/^\/marketing-dashboard\?view=unassigned$/, UNASSIGNED_LEADS],
  // The lead inbox answered at /marketing-inbound/inbox through a redirect.
  [/^\/marketing-inbound\/inbox$/, "/marketing-inbound"],
];

/** Where a bell on My day opens: its own link, brought to the exact tab or workspace the row means. Undefined when there is nothing to open. */
export function bellTarget(bell: Pick<InboxItem, "kind" | "link" | "record">): string | undefined {
  let link = bell.link ?? undefined;
  if (!link) return undefined;
  for (const [from, to] of LEGACY) if (from.test(link)) link = to;
  const plainDeal = new RegExp(`^/deals/(${UUID})$`, "i").exec(link);
  if (plainDeal && CYCLE_BELLS.has(bell.kind)) return dealHref(plainDeal[1]);
  // A moved account's partner row is closed ("Moved to Sales"), so its partner page does not load: it keeps the Sales page it was sent with.
  if (bell.kind === "account_moved_side") return link;
  const account = new RegExp(`^/accounts/(${UUID})$`, "i").exec(link);
  return account ? accountHref(account[1]) : link;
}

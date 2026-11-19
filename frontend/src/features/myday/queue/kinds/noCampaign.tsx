import { ListPlus } from "lucide-react";

import { MenuLink, PrimaryLink, type RowParts } from "./shared";
import type { ItemOf } from "../types";

/** Where each half of the card goes: the Accounts list (or Partnerships') with this person's accounts that have no campaign yet. */
function listFor(workspace: string, prospects: "none" | "some"): string {
  if (workspace === "partner") return `/partners/accounts?no_campaign=1&mine=1`;
  return `/accounts?mine=1&outreach=idle&${prospects === "none" ? "pmax=0" : "pmin=1"}`;
}

/**
 * Accounts they own with no campaign yet (10 Nov 2026): one row with the count, split by what the next move is.
 * Not the sourcing Backlog row, which is the reviewer's pool of unassigned accounts.
 */
export function noCampaignParts(item: ItemOf<"no_campaign">): RowParts {
  const { none_yet: noneYet, not_enrolled: notEnrolled, workspace } = item.source;
  const total = noneYet + notEnrolled;
  const title = `${total} ${total === 1 ? "account has" : "accounts have"} no campaign yet`;
  const pieces = [notEnrolled ? `${notEnrolled} with prospects, nobody enrolled` : null, noneYet ? `${noneYet} with no prospects yet` : null].filter(Boolean);
  const startFirst = notEnrolled > 0;
  return {
    kind: item.kind,
    mark: <ListPlus />,
    title,
    href: listFor(workspace, startFirst ? "some" : "none"),
    subtitle: `${pieces.join(" · ")}. Not parked, held or on a live deal.`,
    primary: (ink) => (
      <PrimaryLink to={listFor(workspace, startFirst ? "some" : "none")} ink={ink}>
        {startFirst ? "Start campaigns" : "Find prospects"}
      </PrimaryLink>
    ),
    menu: startFirst && noneYet ? <MenuLink to={listFor(workspace, "none")}>Find prospects</MenuLink> : undefined,
    label: `${title}. ${pieces.join(", ")}`,
  };
}

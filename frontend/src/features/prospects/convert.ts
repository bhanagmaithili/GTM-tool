import { listDeals } from "@/shared/api/generated/deals/deals";
import type { ProspectDetail } from "@/shared/api/generated/model";
import { linkDealContact, unlinkDealContact } from "@/shared/api/legacy";

const normalise = (name: string) => name.toLowerCase().replace(/[–—]/g, "-").replace(/\s+/g, " ").trim();

/** "Acme – Ana Ruiz": the classic name for a deal converted from a prospect. */
export function convertedDealName(prospect: Pick<ProspectDetail, "name" | "account">): string {
  return prospect.account ? `${prospect.account.name} – ${prospect.name}` : prospect.name;
}

/** The deal this prospect was already converted into, if the account has one by that name. */
export async function existingDealFor(prospect: Pick<ProspectDetail, "name" | "account">): Promise<{ id: string; name: string } | null> {
  if (!prospect.account) return null;
  const board = await listDeals({ account_id: prospect.account.id });
  const wanted = normalise(convertedDealName(prospect));
  return board.items.find((deal) => normalise(deal.name) === wanted) ?? null;
}

const CHAMPION = "champion";

/**
 * The person a deal came from is its champion until someone says otherwise.
 * Creating a deal links the account's people without a role, and linking is
 * idempotent (it keeps the old role), so an existing link is replaced.
 */
export async function linkChampion(dealId: string, prospectId: string) {
  const link = (await linkDealContact(dealId, prospectId, CHAMPION)) as { role?: string | null } | undefined;
  if (link?.role === CHAMPION) return;
  await unlinkDealContact(dealId, prospectId);
  await linkDealContact(dealId, prospectId, CHAMPION);
}

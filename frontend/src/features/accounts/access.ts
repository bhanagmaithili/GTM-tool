import type { AccountDetail, AccountListItem, MeRead } from "@/shared/api/generated/model";
import { isMarketingAccount, isMarketingRole } from "@/shared/session/marketing";

type Account = Pick<AccountListItem, "owner" | "sdr" | "lead_origin" | "shared"> & Partial<Pick<AccountDetail, "marketing_owner" | "marketing_sdr">>;

const acting = (me: MeRead | undefined): me is MeRead => Boolean(me && !me.view_only);

/**
 * The server's rule: the account's AE or SDR (a shared account's marketing AE or SDR too), an admin, or the marketing
 * role on a Marketing Inbound account. View-as is read-only.
 */
export function canEditAccount(me: MeRead | undefined, account: Account): boolean {
  if (!acting(me)) return false;
  if (me.is_admin || (isMarketingRole(me) && isMarketingAccount(account))) return true;
  return [account.owner, account.sdr, account.marketing_owner, account.marketing_sdr].some((person) => person?.id === me.id);
}

/**
 * Who sets the owners: admins; the marketing role sets a marketing-only account's AE and SDR and a shared account's
 * marketing pair, never the sourcing pair Accounts works with.
 */
export function ownerRights(me: MeRead | undefined, account: Pick<AccountListItem, "lead_origin" | "shared">) {
  const marketer = acting(me) && isMarketingRole(me);
  const admin = acting(me) && me.is_admin;
  return { own: admin || (marketer && account.lead_origin === "marketing"), marketing: account.shared && (admin || marketer) };
}

/** Deleting an account: admins, and the marketing role on a marketing-only account. Merging stays with admins. */
export function canDeleteAccount(me: MeRead | undefined, account: Pick<AccountListItem, "lead_origin">): boolean {
  return acting(me) && (me.is_admin || (isMarketingRole(me) && account.lead_origin === "marketing"));
}

/** Changing an account's motion: an admin, or the account's AE (the server's rule). View-as is read-only. */
export function canChangeMotion(me: MeRead | undefined, account: Pick<AccountListItem, "owner">): boolean {
  return acting(me) && (me.is_admin || account.owner?.id === me.id);
}

import type { MeRead } from "@/shared/api/generated/model";

/*
 * The marketing roles (marketing and marketing_head) work Marketing Inbound with admin-level rights, and only there (main's rule, October 2026).
 * Marketing Inbound is its report and lead inbox, its account and prospect lists (origin=marketing), and the records
 * that belong to it: marketing-only and shared accounts, and prospects with the marketing mark. The server checks
 * every write the same way; view-as stays read-only.
 */

type Person = Pick<MeRead, "id" | "role" | "is_admin" | "view_only">;

export function isMarketingRole(me: Pick<MeRead, "role"> | null | undefined): boolean {
  return me?.role === "marketing" || me?.role === "marketing_head"; // the server treats both the same (app/core/dependencies.py)
}

/** Admin-level rights here: admins anywhere, the marketing role only inside Marketing Inbound. */
export function adminHere(me: Person | null | undefined, inMarketingInbound: boolean): boolean {
  return Boolean(me && !me.view_only && (me.is_admin || (inMarketingInbound && isMarketingRole(me))));
}

/** A Marketing Inbound account: marketing-only, or a regular account shared into it. */
export function isMarketingAccount(account: { lead_origin: string | null; shared: boolean }): boolean {
  return account.lead_origin === "marketing" || account.shared;
}

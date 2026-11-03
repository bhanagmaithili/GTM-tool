/** Who may hold an AE or SDR slot, as the server checks it (app/api/v1/endpoints/assignments.py): the marketing role and
 * accounts without a role never own a record, so offering them only ends in an error. Superadmins can (since 2026-10-29). */
const OWNER_ROLES = new Set(["ceo", "superadmin", "admin", "sales_head", "ae", "sdr", "agency"]);

/** Whether this teammate can be picked as a record's owner. A person given without any role (a demo list) is kept. */
export function canOwn(person: { role?: string | null }): boolean {
  return person.role === undefined || OWNER_ROLES.has((person.role ?? "").toLowerCase());
}

/** What the server calls an owner who's been deactivated or isn't in the CRM any more (gtm/modules/deals/owners.py, spec 45.5). */
export const FORMER_USER = "Former user";

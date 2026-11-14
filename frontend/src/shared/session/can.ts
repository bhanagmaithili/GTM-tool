/** Rights only the CEO, the developers and the Head of Sales hold; other admins don't get them (owner, 14 Nov 2026). Matches gtm/platform/identity.py LEADERS_ONLY. */
const LEADERS_ONLY: Record<string, string[]> = { view_sales_review: ["ceo", "superadmin", "sales_head"] };

/** Whether this person may do something: admins can do everything, except what is kept for the leaders. */
export function meCan(me: { role: string; is_admin: boolean; capabilities: string[] } | null | undefined, capability: string): boolean {
  if (!me) return false;
  const only = LEADERS_ONLY[capability];
  if (only) return only.includes(me.role);
  return me.is_admin || me.capabilities.includes(capability);
}

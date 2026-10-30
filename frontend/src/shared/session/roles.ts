/**
 * Who a role is, the same lists as the server's (gtm/platform/identity.py): the owners (the CEO and the developers who
 * build the CRM) hold every power; admin-level roles change every setting, the Head of Sales included; the leaders see
 * the whole team's work, the Head of Marketing too.
 */
export const OWNER_ROLES: ReadonlySet<string> = new Set(["ceo", "superadmin"]);
export const ADMIN_ROLES: ReadonlySet<string> = new Set(["admin", "sales_head", ...OWNER_ROLES]);
export const LEADER_ROLES: ReadonlySet<string> = new Set([...ADMIN_ROLES, "marketing_head"]);
export const MARKETING_ROLES: ReadonlySet<string> = new Set(["marketing", "marketing_head"]);

export const isOwner = (role: string | null | undefined) => OWNER_ROLES.has(role ?? "");
export const isAdminRole = (role: string | null | undefined) => ADMIN_ROLES.has(role ?? "");

/** Whose home My day shows: a rep's own day, or a leader's view of the team (owner, 2026-10-29). */
export type HomeKind = "rep" | "sales_head" | "marketing_head" | "company" | "team";

export function homeKind(role: string | null | undefined): HomeKind {
  if (role === "ceo" || role === "superadmin") return "company";
  if (role === "sales_head") return "sales_head";
  if (role === "marketing_head") return "marketing_head";
  if (role === "admin") return "team";
  return "rep";
}

const LABELS: Record<string, string> = {
  ceo: "CEO",
  superadmin: "Super admin",
  admin: "Admin",
  sales_head: "Head of Sales",
  ae: "AE",
  sdr: "SDR",
  marketing_head: "Head of Marketing",
  marketing: "Marketing",
  agency: "Agency",
};

/** A role as people say it: "Head of Sales", not "sales_head". */
export const roleLabel = (role: string | null | undefined) => LABELS[role ?? ""] ?? (role ?? "").replace(/_/g, " ");

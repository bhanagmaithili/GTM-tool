import type { Role } from "@/shared/api/legacyTeam";
import type { TagColor } from "@/shared/ui";

export const ROLE_INFO: Record<Role, { label: string; color: TagColor; does: string }> = {
  ceo: { label: "CEO", color: "red", does: "The highest role: everything a super admin can do, and the company-wide view. Only super admins give it." },
  superadmin: { label: "Super admin", color: "red", does: "Developer access. Reserved: nobody can be given it here." },
  admin: { label: "Admin", color: "purple", does: "Changes every setting, manages the team and the reports." },
  sales_head: { label: "Head of Sales", color: "purple", does: "Admin access, and a home that shows the team: quota, coverage, deals at risk and leads waiting." },
  ae: { label: "AE", color: "blue", does: "Owns deals and runs them from demo to close." },
  sdr: { label: "SDR", color: "green", does: "Prospects and books the demos." },
  marketing_head: { label: "Head of Marketing", color: "amber", does: "Marketing's access plus approving leads, team knowledge and everyone's scorecards; a home that shows inbound and its pipeline." },
  marketing: { label: "Marketing", color: "amber", does: "Brings in leads and hands them to sales." },
  finance: { label: "Finance", color: "teal", does: "Sees the Approvals page and nothing else: event approval requests, with their amounts and files. Answers one only where the approval order names them. Only admins give it." },
  agency: { label: "Agency", color: "gray", does: "An outside prospecting partner, tracked as the owner of the prospects they work. Doesn't sign in." },
};

/** Roles a manager can give: admin-level ones (Admin, Head of Sales) only by admins, CEO only by super admins, Super admin never. */
export function assignable(isAdmin: boolean, isOwner = false): Role[] {
  const team: Role[] = ["ae", "sdr", "marketing_head", "marketing", "agency"];
  return isAdmin ? [...(isOwner ? (["ceo"] as Role[]) : []), "admin", "sales_head", ...team, "finance"] : team;
}

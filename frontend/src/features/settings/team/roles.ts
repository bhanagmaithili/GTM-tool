import type { Role } from "@/shared/api/legacyTeam";
import type { TagColor } from "@/shared/ui";

export const ROLE_INFO: Record<Role, { label: string; color: TagColor; does: string }> = {
  superadmin: { label: "Super admin", color: "red", does: "Developer access. Reserved: nobody can be given it here." },
  admin: { label: "Admin", color: "purple", does: "Changes every setting, manages the team and the reports." },
  ae: { label: "AE", color: "blue", does: "Owns deals and runs them from demo to close." },
  sdr: { label: "SDR", color: "green", does: "Prospects and books the demos." },
  marketing: { label: "Marketing", color: "amber", does: "Brings in leads and hands them to sales." },
  agency: { label: "Agency", color: "gray", does: "An outside prospecting partner, tracked as the owner of the prospects they work. Doesn't sign in." },
};

/** Roles a manager can give; Admin only by admins, Super admin never. */
export function assignable(isAdmin: boolean): Role[] {
  return isAdmin ? ["admin", "ae", "sdr", "marketing", "agency"] : ["ae", "sdr", "marketing", "agency"];
}

import type { PermissionInfo } from "@/shared/api/generated/model";
import { Switch } from "@/shared/ui";
import { ROLE_INFO } from "../team/roles";

/** Rights kept for named people: not given by any role, not even to admins. The Control panel's "Run the marketing plan" is the one today. */
export const BY_NAME_ONLY = ["marketing_admin", "tier1_approve"];
const BY_NAME_TEXT = "The CEO has it by role. Everyone else, admins included, only by a personal grant by name (see Control panel access below).";

/** One row of the role matrix: the permission, the Admin cell, and a switch per editable role. A right kept for named people shows no switches, because none of them can change it. */
export function PermissionRow<R extends string>({ permission, roles, selected, editable, onToggle }: {
  permission: PermissionInfo; roles: readonly R[]; selected: (role: R) => boolean; editable: boolean; onToggle: (role: R, on: boolean) => void;
}) {
  const byName = BY_NAME_ONLY.includes(permission.key);
  return (
    <tr>
      <td className="px-4 py-2.5">
        <p className="text-fg">{permission.label}</p>
        <p className="text-xs text-fg-muted">{permission.does}</p>
      </td>
      {byName ? (
        <td colSpan={roles.length + 1} className="px-2 py-2.5 text-center text-xs text-fg-muted" title={BY_NAME_TEXT}>CEO by role; everyone else, admins included, only by a personal grant by name</td>
      ) : (
        <>
          <td className="px-2 py-2.5 text-center"><Switch checked disabled label={`Admins: ${permission.label}`} onChange={() => undefined} /></td>
          {roles.map((role) => (
            <td key={role} className="px-2 py-2.5 text-center">
              <Switch checked={selected(role)} disabled={!editable} label={`${ROLE_INFO[role as keyof typeof ROLE_INFO].label}: ${permission.label}`} onChange={(on) => onToggle(role, on)} />
            </td>
          ))}
        </>
      )}
    </tr>
  );
}

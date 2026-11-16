import type { TeamMember } from "@/shared/api/generated/model";
import { Select } from "@/shared/ui";
import { APPROVER_ROLES } from "./sequences";

interface Props {
  value: string;
  onChange: (value: string) => void;
  team: TeamMember[] | undefined;
  empty: string;
  disabled?: boolean;
}

/** Pick a person, or a role that someone holds. Full width so no name is cut off. */
export function ApproverSelect({ value, onChange, team, empty, disabled }: Props) {
  return (
    <Select className="w-full" value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)}>
      <option value="">{empty}</option>
      <optgroup label="People">
        {team?.map((person) => (
          <option key={person.id} value={person.id}>
            {person.name}
          </option>
        ))}
      </optgroup>
      <optgroup label="Roles">
        {APPROVER_ROLES.map((role) => (
          <option key={role.value} value={`role:${role.value}`}>
            {role.label}
          </option>
        ))}
      </optgroup>
    </Select>
  );
}

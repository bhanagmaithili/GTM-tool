import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { Field, Select } from "@/shared/ui";
import type { LeadOwners } from "./leadOwners";

// Who can hold an owner slot, as the classic assignment check allows.
const ASSIGNABLE = new Set(["admin", "ae", "sdr", "agency"]);

interface Props {
  value: LeadOwners;
  onChange: (owners: LeadOwners) => void;
  /** The picked account is a regular one, so it becomes a shared account. */
  regularAccount: boolean;
}

/**
 * A marketing lead's own AE and SDR (admins and the marketing role pick them). On a regular account only the lead
 * joins Marketing Inbound: the account shows there too, with its own marketing AE and SDR, and keeps its sourcing team.
 */
export function LeadOwnerFields({ value, onChange, regularAccount }: Props) {
  const { data: team } = useListTeamMembers({ query: { staleTime: 5 * 60_000 } });
  const people = (team ?? []).filter((member) => ASSIGNABLE.has(member.role));
  const pick = (label: string, slot: keyof LeadOwners) => (
    <Field label={label}>
      <Select value={value[slot]} onChange={(event) => onChange({ ...value, [slot]: event.target.value })}>
        <option value="">Account default</option>
        {people.map((member) => (
          <option key={member.id} value={member.id}>
            {member.name}
          </option>
        ))}
      </Select>
    </Field>
  );
  return (
    <>
      {regularAccount ? (
        <p className="rounded-md bg-surface-raised px-3 py-2 text-xs text-fg-muted sm:col-span-2">
          This account is in Accounts. Only this lead joins Marketing Inbound: the account shows there too, with its own marketing AE and SDR, and keeps
          its sourcing team.
        </p>
      ) : null}
      {pick("Marketing AE", "ae")}
      {pick("Marketing SDR", "sdr")}
    </>
  );
}

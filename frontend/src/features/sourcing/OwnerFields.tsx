import type { PersonRef, TeamMember } from "@/shared/api/generated/model";
import { canOwn } from "@/shared/lib/owners";
import { Field, Select } from "@/shared/ui";

export interface OwnerChoice {
  ae: string;
  sdr: string;
}

/** The AE and SDR to give an account, from people still on the team, each with the suggestion first. Empty leaves that slot as it is. */
export function OwnerFields({ team, value, onChange, suggestedAe, suggestedSdr }: { team: TeamMember[] | undefined; value: OwnerChoice; onChange: (next: OwnerChoice) => void; suggestedAe?: PersonRef | null; suggestedSdr?: PersonRef | null }) {
  const people = (team ?? []).filter(canOwn);
  const aes = people.filter((person) => person.role !== "sdr");
  const sdrs = people.filter((person) => person.role === "sdr");
  const slot = (label: string, key: keyof OwnerChoice, list: TeamMember[], suggested?: PersonRef | null) => (
    <Field label={label} hint={suggested ? `Suggested: ${suggested.name}` : undefined}>
      <Select aria-label={label} value={value[key]} onChange={(event) => onChange({ ...value, [key]: event.target.value })}>
        <option value="">Leave as it is</option>
        {suggested && list.some((person) => person.id === suggested.id) ? <option value={suggested.id}>{suggested.name} (suggested)</option> : null}
        {list
          .filter((person) => person.id !== suggested?.id)
          .map((person) => (
            <option key={person.id} value={person.id}>
              {person.name}
            </option>
          ))}
      </Select>
    </Field>
  );
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {slot("AE", "ae", aes, suggestedAe)}
      {slot("SDR", "sdr", sdrs, suggestedSdr)}
    </div>
  );
}

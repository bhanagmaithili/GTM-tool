import type { TeamMember } from "@/shared/api/generated/model";
import { MultiSelect } from "@/shared/ui";

/** Teammates by email. Someone saved who isn't on the team any more stays visible, so they can be taken off. */
export function PeopleField({ label, team, value, onChange }: { label: string; team: TeamMember[] | undefined; value: string[]; onChange: (next: string[]) => void }) {
  const known = (team ?? []).map((person) => ({ value: person.email.toLowerCase(), label: person.name }));
  const others = value.filter((email) => !known.some((person) => person.value === email)).map((email) => ({ value: email, label: email }));
  return <MultiSelect label={label} options={[...known, ...others]} value={value} onChange={onChange} />;
}

import { Select } from "@/shared/ui";

/** A name longer than this is printed in full under the dropdown as well, in case the dropdown is narrow. */
const LONG = 22;

export interface Person { id: string; name: string }

/**
 * An AE or SDR dropdown that shows the owner's whole name and never blank: an owner who is not on the team list (left, or not loaded) stays as a visible, disabled
 * choice, with a line saying so. The select takes the full width of its cell, so a long name is not cut.
 */
export function OwnerPicker({ label, owner, team, onPick }: { label: string; owner: Person | null | undefined; team: Person[]; onPick: (id: string | null) => void }) {
  const offList = Boolean(owner && !team.some((person) => person.id === owner.id));
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <Select aria-label={label} className="min-w-[14rem] lg:min-w-0" value={owner?.id ?? ""} onChange={(event) => onPick(event.target.value || null)}>
        <option value="">No one</option>
        {team.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}
        {offList && owner ? <option value={owner.id} disabled>{owner.name}</option> : null}
      </Select>
      {offList && owner ? <span className="text-xs break-words text-warning">{owner.name} is no longer on the team</span> : owner && owner.name.length > LONG ? <span className="text-xs break-words text-fg-muted">{owner.name}</span> : null}
    </div>
  );
}

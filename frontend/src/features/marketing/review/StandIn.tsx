import { useState } from "react";

import type { ChainDelegate, TeamMember } from "@/shared/api/generated/model";
import { Button, Select } from "@/shared/ui";
import { KINDS } from "./pieces";

export type StandInChange = { from_id: string | null; to_id: string | null; kinds: string[]; away: boolean };

/** Admins: while an approver is away, a stand-in takes their steps for the kinds you choose (for example Harika for Raghav on articles). Off until you switch it on. */
export function StandIn({ value, team, busy, onSave }: { value: ChainDelegate; team: TeamMember[] | undefined; busy: boolean; onSave: (change: StandInChange) => Promise<void> }) {
  const [from, setFrom] = useState(value.from_person?.id ?? "");
  const [to, setTo] = useState(value.to_person?.id ?? "");
  const [kinds, setKinds] = useState<string[]>(value.kinds);
  const options = team?.map((person) => (
    <option key={person.id} value={person.id}>
      {person.name}
    </option>
  ));
  const save = (away: boolean) => onSave({ from_id: from || null, to_id: to || null, kinds, away });
  return (
    <div className="flex flex-col gap-2" aria-label="Stand-in approver">
      <p className="text-sm font-medium">Stand-in while someone is away</p>
      <p className="text-sm text-fg-muted">{value.away ? "On: pieces sent for review go to the stand-in." : "Off: nothing changes."}</p>
      <Select aria-label="Who is away" value={from} onChange={(event) => setFrom(event.target.value)}>
        <option value="">Who is away</option>
        {options}
      </Select>
      <Select aria-label="Who stands in" value={to} onChange={(event) => setTo(event.target.value)}>
        <option value="">Who stands in</option>
        {options}
      </Select>
      <div className="flex flex-wrap gap-x-3 gap-y-1">
        {KINDS.map((kind) => (
          <label key={kind.value} className="flex items-center gap-1.5 text-sm">
            <input type="checkbox" checked={kinds.includes(kind.value)} onChange={(event) => setKinds((all) => (event.target.checked ? [...all, kind.value] : all.filter((k) => k !== kind.value)))} />
            {kind.label}
          </label>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" disabled={busy || !from || !to || kinds.length === 0} onClick={() => void save(true)}>
          {value.away ? "Save" : "Switch on"}
        </Button>
        <Button disabled={busy || !value.away} onClick={() => void save(false)}>
          Switch off
        </Button>
      </div>
    </div>
  );
}

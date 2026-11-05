import { useState } from "react";

import { Select } from "@/shared/ui";
import { CatchUpCard } from "./CatchUpCard";

/** Annie and admins help reps catch up: pick a rep, and their LinkedIn catch-up is the one the rep sees. */
export function CatchUpForRep({ people }: { people: { user: { id: string; name: string } }[] }) {
  const [picked, setPicked] = useState("");
  const rep = people.find((person) => person.user.id === picked);
  return (
    <div className="flex flex-col gap-3">
      <div data-tour="catchup-rep-picker" className="flex flex-wrap items-center gap-2 text-sm">
        <label htmlFor="catchup-rep" className="font-medium text-fg">
          LinkedIn catch-up for
        </label>
        <Select id="catchup-rep" data-tour="catchup-rep-select" value={picked} onChange={(event) => setPicked(event.target.value)} className="w-auto">
          <option value="">Pick a rep…</option>
          {people.map((person) => (
            <option key={person.user.id} value={person.user.id}>
              {person.user.name}
            </option>
          ))}
        </Select>
      </div>
      {rep ? <CatchUpCard key={rep.user.id} userId={rep.user.id} name={rep.user.name} /> : null}
    </div>
  );
}

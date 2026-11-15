import { Check } from "lucide-react";
import { useState } from "react";

import { cn } from "@/shared/lib/cn";
import { canOwn } from "@/shared/lib/owners";
import { Avatar } from "./avatar";

export interface Pickable {
  id: string;
  name: string;
  role?: string;
  partner?: boolean;
}

interface Props {
  people: Pickable[] | undefined;
  currentId?: string | null;
  onPick: (userId: string | null) => void;
  allowUnassigned?: boolean;
  /** List people with this role first, e.g. SDRs when filling an SDR slot. */
  preferRole?: string;
  /** List the people who work in Partnerships first (the partner backlog), before role order. */
  partnerFirst?: boolean;
  /** List only the people who work in Partnerships (and admins, who hold every capability): a partner account never goes to a Sales AE. */
  partnerOnly?: boolean;
}

/** A searchable list of teammates, for popovers that assign an owner. */
export function PersonPicker({ people, currentId, onPick, allowUnassigned = true, preferRole, partnerFirst, partnerOnly }: Props) {
  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();
  // An AE can also be an SDR, but an SDR can only be an SDR (spec 45.5), so an AE slot never lists SDRs.
  const matches = (people ?? []).filter((person) => canOwn(person) && !(preferRole === "ae" && person.role === "sdr") && (!partnerOnly || person.partner || person.role === "admin") && (!needle || person.name.toLowerCase().includes(needle)));
  // Sorting is stable: within each group the order stays as the list gave it.
  const ordered = [...matches].sort((a, b) => (partnerFirst ? Number(Boolean(b.partner)) - Number(Boolean(a.partner)) : 0) || (preferRole ? Number(b.role === preferRole) - Number(a.role === preferRole) : 0));
  const row =
    "flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm text-fg hover:bg-surface-overlay active:bg-line focus-visible:bg-surface-overlay focus-visible:outline-none";
  return (
    <div className="flex flex-col">
      <input
        autoFocus
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder="Search teammates…"
        aria-label="Search teammates"
        className="m-1 h-8 rounded-md border border-line bg-surface px-2 text-base transition-[border-color,box-shadow] outline-none placeholder:text-fg-subtle focus:border-accent focus:ring-3 focus:ring-ring-soft sm:text-sm"
      />
      <div className="max-h-64 overflow-y-auto p-1 pt-0">
        {allowUnassigned && !needle ? (
          <button type="button" className={row} onClick={() => onPick(null)}>
            <Avatar name={null} />
            <span className="flex-1 text-fg-muted">Unassigned</span>
            <Check className={cn("size-3.5", currentId ? "invisible" : "")} />
          </button>
        ) : null}
        {ordered.map((person) => (
          <button key={person.id} type="button" className={row} onClick={() => onPick(person.id)}>
            <Avatar name={person.name} />
            <span className="min-w-0 flex-1 truncate">{person.name}</span>
            {person.role ? <span className="text-2xs text-fg-subtle uppercase">{person.role}</span> : null}
            <Check className={cn("size-3.5", person.id === currentId ? "" : "invisible")} />
          </button>
        ))}
        {ordered.length === 0 ? <p className="px-2 py-1.5 text-sm text-fg-muted">No one matches</p> : null}
      </div>
    </div>
  );
}

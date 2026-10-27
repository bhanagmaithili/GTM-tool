import { Check } from "lucide-react";
import { useState } from "react";

import type { TeamMember } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Avatar } from "@/shared/ui";

interface Props {
  team: TeamMember[] | undefined;
  currentId?: string | null;
  onPick: (userId: string | null) => void;
  allowUnassigned?: boolean;
}

/** A searchable list of teammates, for popovers that assign an owner. */
export function PersonPicker({ team, currentId, onPick, allowUnassigned = true }: Props) {
  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();
  const people = (team ?? []).filter((member) => !needle || member.name.toLowerCase().includes(needle));
  const row = "flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm text-fg hover:bg-surface-overlay";
  return (
    <div className="flex flex-col">
      <input
        autoFocus
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder="Search teammates…"
        aria-label="Search teammates"
        className="m-1 h-8 rounded-md border border-line bg-surface px-2 text-base outline-none placeholder:text-fg-subtle focus:border-accent sm:text-sm"
      />
      <div className="max-h-64 overflow-y-auto p-1 pt-0">
        {allowUnassigned && !needle ? (
          <button type="button" className={row} onClick={() => onPick(null)}>
            <Avatar name={null} />
            <span className="flex-1 text-fg-muted">Unassigned</span>
            <Check className={cn("size-3.5", currentId ? "invisible" : "")} />
          </button>
        ) : null}
        {people.map((member) => (
          <button key={member.id} type="button" className={row} onClick={() => onPick(member.id)}>
            <Avatar name={member.name} />
            <span className="min-w-0 flex-1 truncate">{member.name}</span>
            <Check className={cn("size-3.5", member.id === currentId ? "" : "invisible")} />
          </button>
        ))}
        {people.length === 0 ? <p className="px-2 py-1.5 text-sm text-fg-muted">No one matches</p> : null}
      </div>
    </div>
  );
}

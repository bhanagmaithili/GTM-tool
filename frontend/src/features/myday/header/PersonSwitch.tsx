import { ChevronDown } from "lucide-react";
import { useState } from "react";

import { Button, Popover, PopoverContent, PopoverTrigger, SearchInput } from "@/shared/ui";

interface Props {
  team: { id: string; name: string }[];
  meId: string;
  /** Whose day is showing. */
  personId: string;
  onPick: (id: string) => void;
}

/** Admins can open anyone's day, read-only. */
export function PersonSwitch({ team, meId, personId, onPick }: Props) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const current = personId === meId ? "me" : (team.find((member) => member.id === personId)?.name ?? "someone");
  const q = search.trim().toLowerCase();
  const matches = team.filter((member) => !q || member.name.toLowerCase().includes(q));
  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) setSearch("");
      }}
    >
      <PopoverTrigger asChild>
        <Button size="sm" variant="ghost" aria-label={`Whose day: ${current}`}>
          Viewing: {current} <ChevronDown />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="flex w-64 flex-col gap-2 p-2">
        <SearchInput autoFocus aria-label="Find a teammate" placeholder="Find a teammate" value={search} onChange={setSearch} />
        <ul className="max-h-72 overflow-y-auto">
          {matches.map((member) => (
            <li key={member.id}>
              <button
                type="button"
                onClick={() => {
                  onPick(member.id);
                  setOpen(false);
                  setSearch("");
                }}
                className="w-full truncate rounded px-2 py-1.5 text-left text-sm text-fg hover:bg-surface-hover aria-[current=true]:font-medium"
                aria-current={member.id === personId}
              >
                {member.id === meId ? "My day" : member.name}
              </button>
            </li>
          ))}
          {matches.length ? null : <li className="px-2 py-1.5 text-sm text-fg-muted">Nobody by that name.</li>}
        </ul>
      </PopoverContent>
    </Popover>
  );
}

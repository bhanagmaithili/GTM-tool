import { CalendarPlus, Plus } from "lucide-react";
import { useState } from "react";

import { SearchInput } from "@/shared/ui";

interface Props {
  events: string[];
  /** Events the account already has, left out of the list. */
  exclude?: string[];
  onPick: (event: string) => void;
}

/** Pick an event from the workspace's list, or type a new one. */
export function EventPicker({ events, exclude = [], onPick }: Props) {
  const [query, setQuery] = useState("");
  const term = query.trim();
  const taken = new Set(exclude.map((event) => event.toLowerCase()));
  const shown = events.filter((event) => !taken.has(event.toLowerCase()) && event.toLowerCase().includes(term.toLowerCase()));
  const isNew = term && !events.some((event) => event.toLowerCase() === term.toLowerCase());

  return (
    <div className="flex flex-col gap-1.5">
      <SearchInput value={query} onChange={setQuery} placeholder="Find or add an event" aria-label="Event" autoFocus />
      <ul className="max-h-56 overflow-y-auto">
        {shown.map((event) => (
          <li key={event}>
            <button type="button" className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-surface-overlay" onClick={() => onPick(event)}>
              <CalendarPlus aria-hidden className="size-3.5 text-fg-muted" /> {event}
            </button>
          </li>
        ))}
        {isNew ? (
          <li>
            <button type="button" className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm font-medium hover:bg-surface-overlay" onClick={() => onPick(term)}>
              <Plus aria-hidden className="size-3.5 text-fg-muted" /> Add “{term}”
            </button>
          </li>
        ) : null}
        {!shown.length && !isNew ? <li className="px-2 py-1.5 text-sm text-fg-muted">Type an event name.</li> : null}
      </ul>
    </div>
  );
}

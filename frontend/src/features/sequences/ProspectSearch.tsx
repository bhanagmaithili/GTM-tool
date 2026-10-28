import { useState } from "react";

import { useListProspects } from "@/shared/api/generated/prospects/prospects";
import { useDebounced } from "@/shared/lib/useDebounced";
import { SearchInput } from "@/shared/ui";

export interface Picked {
  id: string;
  name: string;
}

interface Props {
  onPick: (person: Picked) => void;
  placeholder: string;
  /** Already picked: left out of the results. */
  exclude?: string[];
}

/** Find a prospect by name, email or company and pick them. */
export function ProspectSearch({ onPick, placeholder, exclude = [] }: Props) {
  const [query, setQuery] = useState("");
  const search = useDebounced(query.trim(), 250);
  const found = useListProspects({ q: search, limit: 8 }, { query: { enabled: search.length > 1, staleTime: 30_000 } });
  const items = found.data?.items.filter((prospect) => !exclude.includes(prospect.id));
  return (
    <div className="flex flex-col gap-1">
      <SearchInput value={query} onChange={setQuery} placeholder={placeholder} aria-label={placeholder} />
      {search.length > 1 && items ? (
        <ul className="rounded-md border border-line bg-surface py-1 shadow-card">
          {items.length ? (
            items.map((prospect) => (
              <li key={prospect.id}>
                <button
                  type="button"
                  onClick={() => {
                    onPick({ id: prospect.id, name: prospect.name });
                    setQuery("");
                  }}
                  className="flex w-full flex-col px-2.5 py-1.5 text-left text-sm hover:bg-surface-overlay focus-visible:bg-surface-overlay focus-visible:outline-none"
                >
                  <span className="text-fg">{prospect.name}</span>
                  <span className="truncate text-xs text-fg-muted">{[prospect.title, prospect.account?.name].filter(Boolean).join(" · ") || prospect.email || " "}</span>
                </button>
              </li>
            ))
          ) : (
            <li className="px-2.5 py-1.5 text-sm text-fg-muted">No one matches</li>
          )}
        </ul>
      ) : null}
    </div>
  );
}

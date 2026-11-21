import * as PopoverPrimitive from "@radix-ui/react-popover";
import { Check, ChevronDown, X } from "lucide-react";
import { useState } from "react";

import type { PersonRef } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";

/** ONE dropdown for "pick several people" (approvers, notification recipients, publishers): the chosen people show as removable chips, the list is searchable and ticks the chosen ones. It replaces a row of checkboxes next to names. */
export function PeopleMultiSelect({ label, people, value, onChange, readOnly, placeholder = "Choose people" }: { label: string; people: PersonRef[]; value: string[]; onChange: (ids: string[]) => void; readOnly?: boolean; placeholder?: string }) {
  const [query, setQuery] = useState("");
  const byId = new Map(people.map((p) => [p.id, p.name]));
  const needle = query.trim().toLowerCase();
  const options = needle ? people.filter((p) => p.name.toLowerCase().includes(needle)) : people;
  const toggle = (id: string) => onChange(value.includes(id) ? value.filter((v) => v !== id) : [...value, id]);
  return (
    <div className="flex min-w-0 flex-col gap-2" role="group" aria-label={label}>
      {value.length ? (
        <ul className="flex flex-wrap gap-1.5">
          {value.map((id) => (
            <li key={id} className="inline-flex max-w-full items-center gap-1 rounded-full border border-line bg-surface-overlay py-0.5 pr-1 pl-2.5 text-sm">
              <span className="truncate">{byId.get(id) ?? "Someone no longer listed"}</span>
              {readOnly ? null : (
                <button type="button" aria-label={`Remove ${byId.get(id) ?? "this person"}`} onClick={() => onChange(value.filter((v) => v !== id))} className="grid size-5 place-items-center rounded-full text-fg-subtle hover:bg-line hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                  <X className="size-3" />
                </button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-fg-muted">{readOnly ? "Nobody chosen." : "Nobody chosen yet."}</p>
      )}
      {readOnly ? null : (
        <PopoverPrimitive.Root onOpenChange={(open) => !open && setQuery("")}>
          <PopoverPrimitive.Trigger aria-label={`${label}: add or remove people`} className="inline-flex h-8 w-full max-w-sm items-center justify-between gap-2 rounded-md border border-line bg-surface px-2 text-sm text-fg-muted hover:border-fg-subtle focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <span className="truncate">{value.length ? `${value.length} chosen` : placeholder}</span>
            <ChevronDown className="size-3.5 shrink-0" />
          </PopoverPrimitive.Trigger>
          <PopoverPrimitive.Portal>
            <PopoverPrimitive.Content align="start" sideOffset={4} className="z-50 w-72 rounded-md border border-line bg-surface-floating p-1 shadow-lg">
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search people…" aria-label={`Search ${label}`} className="mb-1 h-8 w-full rounded-md border border-line bg-surface px-2 text-base outline-none placeholder:text-fg-subtle focus:border-accent sm:text-sm" />
              <div className="max-h-64 overflow-y-auto">
                {options.length === 0 ? <p className="px-2 py-1.5 text-sm text-fg-muted">Nobody matches</p> : null}
                {options.map((p) => {
                  const on = value.includes(p.id);
                  return (
                    <button key={p.id} type="button" role="menuitemcheckbox" aria-checked={on} onClick={() => toggle(p.id)} className="flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm text-fg hover:bg-surface-overlay focus-visible:bg-surface-overlay focus-visible:outline-none">
                      <Check className={cn("size-3.5 shrink-0", !on && "invisible")} />
                      <span className="truncate">{p.name}</span>
                    </button>
                  );
                })}
              </div>
            </PopoverPrimitive.Content>
          </PopoverPrimitive.Portal>
        </PopoverPrimitive.Root>
      )}
    </div>
  );
}

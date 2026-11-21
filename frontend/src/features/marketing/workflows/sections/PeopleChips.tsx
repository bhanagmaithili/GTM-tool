import { X } from "lucide-react";

import { Select } from "@/shared/ui";

type Person = { value: string; label: string };

/** Chosen people as chips that show just the name (with a remove ×), and one dropdown to add another. `max` caps how many can be chosen. */
export function PeopleChips({ label, people, value, onChange, max, disabled }: { label: string; people: Person[]; value: string[]; onChange: (ids: string[]) => void; max?: number; disabled?: boolean }) {
  const left = people.filter((p) => !value.includes(p.value));
  const full = max !== undefined && value.length >= max;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {value.map((id) => (
        <span key={id} className="inline-flex items-center gap-1 rounded-full border border-line-subtle bg-surface-overlay px-2 py-0.5 text-xs text-fg">
          {people.find((p) => p.value === id)?.label ?? "Unknown person"}
          {disabled ? null : <button type="button" aria-label={`Remove ${people.find((p) => p.value === id)?.label ?? "person"} from ${label}`} className="text-fg-subtle hover:text-fg" onClick={() => onChange(value.filter((v) => v !== id))}><X className="size-3" /></button>}
        </span>
      ))}
      {disabled || full ? null : (
        <Select aria-label={`Add to ${label}`} className="h-7 w-44 text-xs" value="" onChange={(e) => e.target.value && onChange([...value, e.target.value])}>
          <option value="">{value.length ? "Add another…" : "Choose…"}</option>{left.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
        </Select>
      )}
    </div>
  );
}

import type { PersonRef } from "@/shared/api/generated/model";
import { Select } from "@/shared/ui";

/** One person from the people list (author, researcher, owner). A single dropdown, never a list of checkboxes. */
export function PersonSelect({ label, people, value, onChange, readOnly, empty = "Not chosen" }: { label: string; people: PersonRef[]; value: string; onChange: (id: string) => void; readOnly?: boolean; empty?: string }) {
  return (
    <Select aria-label={label} value={value} disabled={readOnly} onChange={(e) => onChange(e.target.value)}>
      <option value="">{empty}</option>
      {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
    </Select>
  );
}

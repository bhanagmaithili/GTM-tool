import type { TeamMember } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Field, Input, Select } from "@/shared/ui";
import { dueWords, isLate, optionsWith } from "./shared";

interface Person { id: string; name: string }

/**
 * Who gets a booth item or a shipment done, and by when. People who can edit get an Owner select (the team; "No owner" is a choice, so it is never blank, and an
 * owner who is no longer on the team list stays visible) and a Due date, one under the other on a phone. Everyone else reads them: the date in words, red once
 * it is past and the item is still open.
 */
export function OwnerDue({ label, owner, due, open, editable, busy, team, onChange }: {
  label: string;
  owner?: Person | null;
  due?: string | null;
  open: boolean;
  editable: boolean;
  busy: boolean;
  team: TeamMember[];
  onChange: (fields: { owner_id?: string | null; due_date?: string | null }) => void;
}) {
  const late = isLate(due, open);
  if (!editable) {
    return owner || due ? (
      <p className="flex w-full flex-wrap gap-x-3 text-xs text-fg-muted">
        {owner ? <span>Owner: {owner.name}</span> : null}
        {due ? <span className={cn(late && "font-medium text-danger")}>Due: {dueWords(due)}{late ? " (late)" : ""}</span> : null}
      </p>
    ) : null;
  }
  const names: Record<string, string> = { "": "No owner", ...Object.fromEntries(team.map((person) => [person.id, person.name])) };
  if (owner && !(owner.id in names)) names[owner.id] = owner.name; // someone no longer on the list is still shown
  return (
    <div className="flex w-full flex-col gap-2 sm:flex-row sm:[&>*]:flex-1">
      <Field label="Owner">
        <Select aria-label={`${label} owner`} value={owner?.id ?? ""} disabled={busy} onChange={(e) => onChange({ owner_id: e.target.value || null })}>
          {optionsWith(owner?.id ?? "", names).map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
        </Select>
      </Field>
      <Field label="Due date" hint={due ? <span className={cn(late && "font-medium text-danger")}>{dueWords(due)}{late ? " (late)" : ""}</span> : undefined}>
        <Input type="date" aria-label={`${label} due date`} defaultValue={due ?? ""} disabled={busy} onChange={(e) => onChange({ due_date: e.target.value || null })} />
      </Field>
    </div>
  );
}

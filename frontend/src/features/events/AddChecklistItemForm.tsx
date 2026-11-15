import { useState } from "react";

import { addEventChecklistItem } from "@/shared/api/generated/events/events";
import type { ChecklistItemNew } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, Field, Input, Select, toast } from "@/shared/ui";
import { STAGES } from "./labels";

/** One more item on the checklist: what, by which stage, who and when. Nothing is sent from here. */
export function AddChecklistItemForm({ eventId, onAdded, onCancel }: { eventId: string; onAdded: () => void; onCancel: () => void }) {
  const team = useListTeamMembers({ query: { staleTime: 5 * 60_000 } }).data ?? [];
  const [label, setLabel] = useState("");
  const [stage, setStage] = useState<(typeof STAGES)[number]>("Proposed");
  const [group, setGroup] = useState("");
  const [owner, setOwner] = useState("");
  const [due, setDue] = useState("");
  const [required, setRequired] = useState(false);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const problem = label.trim() ? null : "Say what needs doing";

  const save = async () => {
    setTried(true);
    if (problem) return;
    const body: ChecklistItemNew = { stage, label: label.trim(), required, ...(group.trim() ? { group: group.trim() } : {}), ...(owner ? { owner_id: owner } : {}), ...(due ? { due_date: due } : {}) };
    setSaving(true);
    try {
      await addEventChecklistItem(eventId, body);
      toast.success("Item added");
      onAdded();
      onCancel();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The item didn't save.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form data-tour="event-checklist-add-form" className="grid gap-3 rounded-md border border-line-subtle p-3 sm:grid-cols-3" onSubmit={(submitted) => { submitted.preventDefault(); void save(); }}>
      <Field label="What needs doing" error={tried ? problem ?? undefined : undefined} className="sm:col-span-3"><Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Booth artwork to the printer" /></Field>
      <Field label="Stage">
        <Select value={stage} onChange={(e) => setStage(e.target.value as (typeof STAGES)[number])}>{STAGES.map((name) => <option key={name} value={name}>{name}</option>)}</Select>
      </Field>
      <Field label="Group (optional)"><Input value={group} onChange={(e) => setGroup(e.target.value)} /></Field>
      <Field label="Owner">
        <Select value={owner} onChange={(e) => setOwner(e.target.value)}>
          <option value="">No owner</option>
          {team.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}
        </Select>
      </Field>
      <Field label="Due date"><Input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
      <label className="flex items-center gap-2 self-end pb-2 text-sm"><input type="checkbox" checked={required} onChange={(e) => setRequired(e.target.checked)} /> Required</label>
      <div className="flex items-end justify-end gap-2 sm:col-span-1">
        <Button type="button" size="sm" onClick={onCancel}>Cancel</Button>
        <Button type="submit" size="sm" variant="primary" loading={saving}>Add item</Button>
      </div>
    </form>
  );
}

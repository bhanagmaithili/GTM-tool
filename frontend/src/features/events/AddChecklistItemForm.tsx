import { useState } from "react";

import { addEventChecklistItem } from "@/shared/api/generated/events/events";
import type { ChecklistItemNew } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, Field, Input, Select, toast } from "@/shared/ui";
import { STAGES } from "./labels";
import { optionsWith } from "./logistics/shared";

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

  const stageMap = Object.fromEntries(STAGES.map((name) => [name, name]));
  const ownerMap: Record<string, string> = { "": "No owner", ...Object.fromEntries(team.map((person) => [person.id, person.name])) };
  return (
    <form data-tour="event-checklist-add-form" className="grid grid-cols-1 gap-3 rounded-md border border-line-subtle p-3 sm:grid-cols-2" onSubmit={(submitted) => { submitted.preventDefault(); void save(); }}>
      <Field label="What needs doing" error={tried ? problem ?? undefined : undefined} className="sm:col-span-2"><Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Booth artwork to the printer" /></Field>
      <Field label="Stage">
        <Select value={stage} onChange={(e) => setStage(e.target.value as (typeof STAGES)[number])}>{optionsWith(stage, stageMap).map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}</Select>
      </Field>
      <Field label="Group (optional)"><Input value={group} onChange={(e) => setGroup(e.target.value)} /></Field>
      <Field label="Owner">
        <Select value={owner} onChange={(e) => setOwner(e.target.value)}>{optionsWith(owner, ownerMap).map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}</Select>
      </Field>
      <Field label="Due date"><Input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
      <div className="flex flex-wrap items-center gap-x-2 text-sm sm:col-span-2"><label className="flex items-center gap-2"><input type="checkbox" checked={required} onChange={(e) => setRequired(e.target.checked)} /> Required</label><span className="text-xs text-fg-muted">A required item must be closed before its stage can close.</span></div>
      <div className="flex flex-col-reverse gap-2 sm:col-span-2 sm:flex-row sm:justify-end">
        <Button type="button" size="sm" className="w-full sm:w-auto" onClick={onCancel}>Cancel</Button>
        <Button type="submit" size="sm" variant="primary" className="w-full sm:w-auto" loading={saving}>Add item</Button>
      </div>
    </form>
  );
}

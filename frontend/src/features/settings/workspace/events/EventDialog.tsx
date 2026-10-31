import { useEffect, useState } from "react";

import type { EventRow, EventsOverview } from "@/shared/api/generated/model";
import { createCrmEvent, updateCrmEvent } from "@/shared/api/generated/events/events";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, MultiSelect, Switch, Textarea, toast } from "@/shared/ui";

interface Draft {
  name: string;
  website: string;
  location: string;
  date_start: string;
  date_end: string;
  beacon_attending: boolean;
  beacon_people: string[];
  notes: string;
}

const BLANK: Draft = { name: "", website: "", location: "", date_start: "", date_end: "", beacon_attending: false, beacon_people: [], notes: "" };

function draftOf(event: EventRow | null): Draft {
  if (!event) return BLANK;
  return {
    name: event.name, website: event.website ?? "", location: event.location ?? "", date_start: event.date_start ?? "", date_end: event.date_end ?? "", beacon_attending: event.beacon_attending,
    beacon_people: (event.beacon_people ?? []).map((person) => person.id), notes: event.notes ?? "",
  }; // prettier-ignore
}

/** Add or change an event. A new one gets its sweep straight away: this edition and the two before. */
export function EventDialog({ open, event, onClose, onSaved }: { open: boolean; event: EventRow | null; onClose: () => void; onSaved: (next: EventsOverview) => void }) {
  const [draft, setDraft] = useState<Draft>(BLANK);
  const [saving, setSaving] = useState(false);
  const { data: team } = useListTeamMembers({ query: { enabled: open } });
  useEffect(() => {
    if (open) setDraft(draftOf(event));
  }, [open, event]);
  const patch = (changes: Partial<Draft>) => setDraft((current) => ({ ...current, ...changes }));
  const save = async () => {
    setSaving(true);
    const body = { ...draft, name: draft.name.trim(), website: draft.website.trim() || null, location: draft.location.trim() || null, date_start: draft.date_start || null, date_end: draft.date_end || null, notes: draft.notes.trim() || null };
    try {
      onSaved(event ? await updateCrmEvent(event.id, body) : await createCrmEvent(body));
      toast.success(event ? "Event saved" : "Event added");
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the event");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={event ? `Edit ${event.name}` : "Add an event"}
      description={event ? undefined : "Studio looks for its participants within a minute, for this edition and the two before."}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={saving || !draft.name.trim()} onClick={save}>
            {saving ? "Saving…" : "Save"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Name">
          <Input value={draft.name} maxLength={200} onChange={(change) => patch({ name: change.target.value })} />
        </Field>
        <Field label="Website" hint="Where Studio starts looking for sponsors and speakers.">
          <Input value={draft.website} placeholder="https://" maxLength={1000} onChange={(change) => patch({ website: change.target.value })} />
        </Field>
        <Field label="Location">
          <Input value={draft.location} maxLength={200} onChange={(change) => patch({ location: change.target.value })} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Starts">
            <Input type="date" value={draft.date_start} onChange={(change) => patch({ date_start: change.target.value })} />
          </Field>
          <Field label="Ends">
            <Input type="date" value={draft.date_end} onChange={(change) => patch({ date_end: change.target.value })} />
          </Field>
        </div>
        <span className="flex items-center gap-2 text-sm text-fg">
          <Switch checked={draft.beacon_attending} label="Beacon is going" onChange={(beacon_attending) => patch({ beacon_attending })} />
          Beacon is going
        </span>
        {draft.beacon_attending ? (
          <Field label="Who's going" hint="They hear who's taking part, 14 and 3 days before.">
            <MultiSelect label="People" options={(team ?? []).map((person) => ({ value: person.id, label: person.name }))} value={draft.beacon_people} onChange={(beacon_people) => patch({ beacon_people })} />
          </Field>
        ) : null}
        <Field label="Notes">
          <Textarea rows={2} value={draft.notes} maxLength={5000} onChange={(change) => patch({ notes: change.target.value })} />
        </Field>
      </div>
    </Dialog>
  );
}

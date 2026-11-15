import { useState } from "react";

import { updateCrmEvent } from "@/shared/api/generated/events/events";
import type { EventChange, EventRow } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { toCents } from "./labels";

/** Edit the facts about an event that no other screen sets: dates, place, organiser, owner and the expected cost. The name stays as it is. */
export function EditDetailsDialog({ eventId, event, onClose, onSaved }: { eventId: string; event: EventRow; onClose: () => void; onSaved: () => void }) {
  const team = useListTeamMembers({ query: { staleTime: 5 * 60_000 } }).data ?? [];
  const [start, setStart] = useState(event.date_start ?? "");
  const [end, setEnd] = useState(event.date_end ?? "");
  const [location, setLocation] = useState(event.location ?? "");
  const [city, setCity] = useState(event.city ?? "");
  const [organiser, setOrganiser] = useState(event.organiser ?? "");
  const [owner, setOwner] = useState(event.owner?.id ?? "");
  const [cost, setCost] = useState(event.expected_cost_cents != null ? String(event.expected_cost_cents / 100) : "");
  const [currency, setCurrency] = useState(event.currency ?? "USD");
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);

  const cents = toCents(cost);
  const problem = start && end && end < start ? "The end date is before the start date" : cents === undefined ? "Expected cost must be a number" : !/^[A-Za-z]{3}$/.test(currency.trim()) ? "Currency is three letters, like USD" : null;

  const save = async () => {
    setTried(true);
    if (problem) return;
    const body: EventChange = {};
    const text = (value: string) => value.trim() || null;
    if ((start || null) !== (event.date_start ?? null)) body.date_start = start || null;
    if ((end || null) !== (event.date_end ?? null)) body.date_end = end || null;
    if (text(location) !== (event.location ?? null)) body.location = text(location);
    if (text(city) !== (event.city ?? null)) body.city = text(city);
    if (text(organiser) !== (event.organiser ?? null)) body.organiser = text(organiser);
    if ((owner || null) !== (event.owner?.id ?? null)) body.owner_id = owner || null;
    if ((cents ?? null) !== (event.expected_cost_cents ?? null)) body.expected_cost_cents = cents ?? null;
    if (currency.trim().toUpperCase() !== (event.currency ?? "USD")) body.currency = currency.trim().toUpperCase();
    if (!Object.keys(body).length) return onClose();
    setSaving(true);
    try {
      await updateCrmEvent(eventId, body);
      toast.success("Event details saved");
      onSaved();
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The details didn't save.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !saving && onClose()}
      title="Edit details"
      description="Changing the start date starts the pre-event alerts again. Nothing is sent from here."
      footer={
        <>
          {tried && problem ? <span className="min-w-0 flex-1 self-center text-sm text-danger">{problem}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={saving} onClick={() => void save()}>Save details</Button>
        </>
      }
    >
      <form className="grid grid-cols-2 gap-3" onSubmit={(submitted) => { submitted.preventDefault(); void save(); }}>
        <Field label="Start date"><Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="End date"><Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
        <Field label="Location"><Input value={location} onChange={(e) => setLocation(e.target.value)} /></Field>
        <Field label="City"><Input value={city} onChange={(e) => setCity(e.target.value)} /></Field>
        <Field label="Organiser"><Input value={organiser} onChange={(e) => setOrganiser(e.target.value)} /></Field>
        <Field label="Owner">
          <Select value={owner} onChange={(e) => setOwner(e.target.value)}>
            <option value="">No owner</option>
            {team.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}
          </Select>
        </Field>
        <Field label="Expected cost" hint="In whole currency units, like 33500">
          <Input inputMode="decimal" value={cost} onChange={(e) => setCost(e.target.value)} />
        </Field>
        <Field label="Currency"><Input maxLength={3} value={currency} onChange={(e) => setCurrency(e.target.value)} /></Field>
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

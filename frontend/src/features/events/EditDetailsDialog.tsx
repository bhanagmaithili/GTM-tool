import { useState } from "react";

import { updateCrmEvent } from "@/shared/api/generated/events/events";
import type { EventChange, EventRow } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { FORMAT_SUGGESTIONS, toCents } from "./labels";
import { CURRENCIES, optionsWith } from "./logistics/shared";

const CURRENCY_LABELS: Record<string, string> = Object.fromEntries(CURRENCIES.map((code) => [code, code]));
const day = (iso: string) => {
  const date = new Date(`${iso}T00:00:00`);
  return Number.isNaN(date.getTime()) ? undefined : date.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
};

/** Edit the facts about an event that no other screen sets: dates, place, organiser, owner and the expected cost. The name stays as it is. */
export function EditDetailsDialog({ eventId, event, onClose, onSaved }: { eventId: string; event: EventRow; onClose: () => void; onSaved: () => void }) {
  const team = useListTeamMembers({ query: { staleTime: 5 * 60_000 } }).data ?? [];
  const [start, setStart] = useState(event.date_start ?? "");
  const [end, setEnd] = useState(event.date_end ?? "");
  const [location, setLocation] = useState(event.location ?? "");
  const [city, setCity] = useState(event.city ?? "");
  const [organiser, setOrganiser] = useState(event.organiser ?? "");
  const [format, setFormat] = useState(event.format ?? "");
  const [stand, setStand] = useState(event.stand ?? "");
  const [passOffer, setPassOffer] = useState(event.pass_offer ?? "");
  const [owner, setOwner] = useState(event.owner?.id ?? "");
  const [cost, setCost] = useState(event.expected_cost_cents != null ? String(event.expected_cost_cents / 100) : "");
  const [currency, setCurrency] = useState(event.currency ?? "USD");
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);

  const [apiError, setApiError] = useState<string | null>(null);
  const [discarding, setDiscarding] = useState(false);

  // The owner list: "No owner", the team, and the current owner when they are not in the team (left, inactive, or the team is still loading), so the select never reads "No owner" while an owner is set.
  const ownerLabels: Record<string, string> = { "": "No owner" };
  for (const person of team) ownerLabels[person.id] = person.name;
  const ownerId = event.owner?.id;
  if (ownerId && !(ownerId in ownerLabels)) ownerLabels[ownerId] = event.owner?.name ? event.owner.name : `Current owner (${ownerId.slice(0, 8)})`;
  const ownerOptions = optionsWith(owner, ownerLabels);
  const offList = !!owner && !team.some((person) => person.id === owner);
  // A native select and a text box cut a long value to one line, so the full text is also written under the field.
  const ownerHint = owner ? `${ownerLabels[owner] ?? ""}${offList ? " (not in the team list)" : ""}` : undefined;

  const cents = toCents(cost);
  const dateProblem = start && end && end < start ? "The end date is before the start date" : null;
  const costProblem = cents === undefined ? "Expected cost must be a number, like 33500" : null;
  const currencyProblem = !/^[A-Za-z]{3}$/.test(currency.trim()) ? "Choose a currency" : null;
  const problem = dateProblem ?? costProblem ?? currencyProblem;

  /** Only what the person changed: an owner they never touched is not sent, so it can't be cleared by accident. */
  const changes = (): EventChange => {
    const body: EventChange = {};
    const text = (value: string) => value.trim() || null;
    if ((start || null) !== (event.date_start ?? null)) body.date_start = start || null;
    if ((end || null) !== (event.date_end ?? null)) body.date_end = end || null;
    if (text(location) !== (event.location ?? null)) body.location = text(location);
    if (text(city) !== (event.city ?? null)) body.city = text(city);
    if (text(organiser) !== (event.organiser ?? null)) body.organiser = text(organiser);
    if (text(format) !== (event.format ?? null)) body.format = text(format);
    if (text(stand) !== (event.stand ?? null)) body.stand = text(stand);
    if (text(passOffer) !== (event.pass_offer ?? null)) body.pass_offer = text(passOffer);
    if ((owner || null) !== (event.owner?.id ?? null)) body.owner_id = owner || null;
    if ((cents ?? null) !== (event.expected_cost_cents ?? null)) body.expected_cost_cents = cents ?? null;
    if (currency.trim().toUpperCase() !== (event.currency ?? "USD")) body.currency = currency.trim().toUpperCase();
    return body;
  };
  const dirty = Object.keys(changes()).length > 0;
  const close = () => (dirty && !discarding ? setDiscarding(true) : onClose());

  const save = async () => {
    setTried(true);
    setApiError(null);
    if (problem) return;
    const body = changes();
    if (!Object.keys(body).length) return onClose();
    setSaving(true);
    try {
      await updateCrmEvent(eventId, body);
      toast.success("Event details saved");
      onSaved();
      onClose();
    } catch (error) {
      setApiError(isApiError(error) ? error.message : "The details didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !saving && close()}
      title="Edit details"
      description="Changing the start date starts the pre-event alerts again. Nothing is sent from here."
      footer={
        <>
          {apiError ? <p role="alert" className="w-full text-sm text-danger [overflow-wrap:anywhere]">{apiError}</p> : null}
          {discarding ? <p className="w-full text-sm text-fg">You have changes that are not saved. Leave without saving them?</p> : null}
          {discarding ? (
            <>
              <Button className="w-full sm:w-auto" onClick={() => setDiscarding(false)}>Keep editing</Button>
              <Button className="w-full sm:w-auto" variant="danger" onClick={onClose}>Discard changes</Button>
            </>
          ) : (
            <>
              <Button className="w-full sm:w-auto" onClick={close}>Cancel</Button>
              <Button className="w-full sm:w-auto" variant="primary" loading={saving} onClick={() => void save()}>Save details</Button>
            </>
          )}
        </>
      }
    >
      <form className="flex flex-col gap-3" onSubmit={(submitted) => { submitted.preventDefault(); void save(); }}>
        <Field label="Start date" hint={start ? day(start) : undefined}><Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="End date" hint={end ? day(end) : undefined} error={dateProblem ?? undefined}><Input type="date" min={start || undefined} value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
        <Field label="Location"><Input value={location} onChange={(e) => setLocation(e.target.value)} /></Field>
        <Field label="City"><Input value={city} onChange={(e) => setCity(e.target.value)} /></Field>
        <Field label="Organiser" hint={organiser.length > 28 ? organiser : undefined}><Input value={organiser} onChange={(e) => setOrganiser(e.target.value)} /></Field>
        <Field label="Our stand" hint="Used as {{event_stand}} in sequences started from this event."><Input maxLength={80} value={stand} onChange={(e) => setStand(e.target.value)} /></Field>
        <Field label="Pass offer" hint="In words, for example: two free passes for your team. Used as {{event_pass_offer}}."><Input maxLength={1000} value={passOffer} onChange={(e) => setPassOffer(e.target.value)} /></Field>
        <Field label="Format" hint="An optional label, like Fireside chat. It doesn't change the type or the checklist.">
          <Input list="event-format-suggestions" maxLength={40} value={format} onChange={(e) => setFormat(e.target.value)} />
        </Field>
        <datalist id="event-format-suggestions">{FORMAT_SUGGESTIONS.map((name) => <option key={name} value={name} />)}</datalist>
        <Field label="Owner" hint={ownerHint}>
          <Select value={owner} onChange={(e) => setOwner(e.target.value)}>
            {ownerOptions.map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
          </Select>
        </Field>
        <Field label="Expected cost" hint="The amount in the currency below, like 33500 or 33500.50" error={tried ? costProblem ?? undefined : undefined}>
          <Input inputMode="decimal" value={cost} onChange={(e) => setCost(e.target.value)} />
        </Field>
        <Field label="Currency" error={tried ? currencyProblem ?? undefined : undefined}>
          <Select value={currency} onChange={(e) => setCurrency(e.target.value)}>
            {optionsWith(currency, CURRENCY_LABELS).map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
          </Select>
        </Field>
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

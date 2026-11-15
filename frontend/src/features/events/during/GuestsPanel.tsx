import { Badge, Button, EmptyState, Spinner } from "@/shared/ui";

import { useEditGuest, useGuests } from "./api";

/** Today's expected guests, for the booth captain: who, their host, the time and the gift to have ready. */
export function GuestsPanel({ eventId }: { eventId: string }) {
  const guests = useGuests(eventId);
  const edit = useEditGuest(eventId);
  if (guests.isLoading) return <Spinner />;
  if (!guests.data?.length) return <EmptyState title="No expected guests yet" description="Guests tagged to this event's booth show here with their host, time and gift." />;
  return (
    <ul className="flex flex-col gap-2" data-tour="event-guests">
      {guests.data.map((guest) => (
        <li key={guest.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface-raised px-3 py-2">
          <div className="min-w-0">
            <div className="font-medium">
              {guest.person}
              {guest.account_name ? <span className="text-fg-muted"> · {guest.account_name}</span> : null}
            </div>
            <div className="text-xs text-fg-muted">
              {guest.time ? new Date(guest.time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "No time set"}
              {guest.host ? ` · host ${guest.host}` : ""}
              {guest.gift ? ` · gift: ${guest.gift}` : ""}
            </div>
          </div>
          <div className="flex items-center gap-2">
            {guest.attended ? <Badge tone="success">Here</Badge> : null}
            {guest.gift ? (
              <Button size="sm" variant={guest.gift_given ? "ghost" : "secondary"} onClick={() => edit.mutate({ id: guest.id, edit: { gift_given: !guest.gift_given } })}>
                {guest.gift_given ? "Gift given" : "Gave the gift"}
              </Button>
            ) : null}
            {!guest.attended ? (
              <Button size="sm" onClick={() => edit.mutate({ id: guest.id, edit: { attended: true } })}>
                Arrived
              </Button>
            ) : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

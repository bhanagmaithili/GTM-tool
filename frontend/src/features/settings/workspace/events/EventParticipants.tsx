import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { confirmEventParticipation, getListCrmEventsQueryKey, getListEventParticipantsQueryKey, rejectEventParticipation, useListEventParticipants } from "@/shared/api/generated/events/events";
import type { Participant } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, EmptyState, ErrorState, Skeleton, Tag, toast } from "@/shared/ui";
import { ROLE_LABELS, SEGMENT_LABELS } from "./labels";

function Row({ person, editable, onDecide, busy }: { person: Participant; editable: boolean; onDecide: (person: Participant, keep: boolean) => void; busy: boolean }) {
  return (
    <li className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1.5 px-4 py-2.5">
      <div className="min-w-0 flex-1 basis-64">
        <div className="flex flex-wrap items-center gap-1.5 text-sm">
          <Link to={`/accounts/${person.company_id}`} className="font-medium text-fg hover:underline">
            {person.company_name}
          </Link>
          <Tag>{ROLE_LABELS[person.role] ?? person.role}</Tag>
          <span className="text-xs text-fg-muted tabular-nums">{person.edition_year}</span>
          {person.segment ? <Tag color="blue">{SEGMENT_LABELS[person.segment] ?? person.segment}</Tag> : null}
          {person.confirmed ? null : <Tag color="amber">To confirm</Tag>}
          {person.owner ? <span className="text-xs text-fg-muted">{person.owner.name}</span> : null}
          {person.source_url ? (
            <a href={person.source_url} target="_blank" rel="noreferrer noopener" className="text-xs text-accent hover:underline">
              Source
            </a>
          ) : null}
        </div>
        {person.confirmed ? null : <p className="mt-0.5 text-xs break-words text-fg-muted">Matched on its name: "{person.matched_text ?? person.company_name}"</p>}
        {person.contacts?.length ? <p className="mt-0.5 text-xs break-words text-fg-muted">We know {person.contacts.map((contact) => (contact.title ? `${contact.name} (${contact.title})` : contact.name)).join(", ")}</p> : null}
      </div>
      {editable && !person.confirmed ? (
        <div className="flex items-center gap-1">
          <Button size="sm" disabled={busy} onClick={() => onDecide(person, true)}>
            Confirm
          </Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => onDecide(person, false)}>
            Not them
          </Button>
        </div>
      ) : null}
    </li>
  );
}

/** Who's taking part in one event, with what an attendee needs: the role, the segment, the owner and who we know there. */
export function EventParticipants({ eventId, editable }: { eventId: string; editable: boolean }) {
  const queryClient = useQueryClient();
  const query = useListEventParticipants(eventId);
  const [busy, setBusy] = useState(false);
  if (query.isLoading) return <Skeleton className="m-4 h-24" />;
  if (query.error || !query.data) return <ErrorState title="Who's taking part didn't load" />;
  const decide = async (person: Participant, keep: boolean) => {
    setBusy(true);
    try {
      await (keep ? confirmEventParticipation(person.id) : rejectEventParticipation(person.id));
      await Promise.all([queryClient.invalidateQueries({ queryKey: getListEventParticipantsQueryKey(eventId) }), queryClient.invalidateQueries({ queryKey: getListCrmEventsQueryKey() })]);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that");
    } finally {
      setBusy(false);
    }
  };
  if (!query.data.length) return <EmptyState title="Nobody found yet" description="Companies from the watchlist show up here once a sweep finds them." />;
  return (
    <ul className="divide-y divide-line-subtle bg-surface">
      {query.data.map((person) => (
        <Row key={person.id} person={person} editable={editable} busy={busy} onDecide={decide} />
      ))}
    </ul>
  );
}

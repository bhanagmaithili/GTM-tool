import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { addEventBoothTime, bookEventBoothTime, confirmEventBoothMeeting, getGetEventBoothQueryKey, useGetEventBooth, useListEventAccounts } from "@/shared/api/generated/event-accounts/event-accounts";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, EmptyState, ErrorState, Field, Input, Select, Skeleton, toast } from "@/shared/ui";

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** The booth schedule: times with a named host, the meetings booked into them, and the ones to confirm. Exported for the event page's Booth tab. */
export function BoothSchedule({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const { data, isLoading, isError } = useGetEventBooth(eventId);
  const { data: team } = useListTeamMembers();
  const { data: list } = useListEventAccounts(eventId);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [host, setHost] = useState("");
  const [accountId, setAccountId] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGetEventBoothQueryKey(eventId) });
  const guarded = async (work: () => Promise<unknown>) => {
    try {
      await work();
      await refresh();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    }
  };
  if (isLoading) return <Skeleton className="h-32" />;
  if (isError || !data) return <ErrorState title="Couldn't load the booth schedule" />;
  return (
    <div className="flex flex-col gap-3" data-tour="event-booth">
      {data.unconfirmed ? <Badge tone="warning">{data.unconfirmed} meeting{data.unconfirmed === 1 ? "" : "s"} to confirm</Badge> : null}
      {data.can_edit ? (
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Starts">
            <Input type="datetime-local" value={start} onChange={(event) => setStart(event.target.value)} />
          </Field>
          <Field label="Ends">
            <Input type="datetime-local" value={end} onChange={(event) => setEnd(event.target.value)} />
          </Field>
          <Field label="Host">
            <Select value={host} onChange={(event) => setHost(event.target.value)}>
              <option value="">No host yet</option>
              {(team ?? []).map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </Select>
          </Field>
          <Button variant="primary" disabled={!start || !end} onClick={() => guarded(() => addEventBoothTime(eventId, { starts_at: new Date(start).toISOString(), ends_at: new Date(end).toISOString(), host_user_id: host || null }))}>
            Add time
          </Button>
        </div>
      ) : null}
      {data.items.length === 0 ? (
        <EmptyState title="No booth times yet" description="Add the times someone will be at the booth, with a host for each." />
      ) : (
        <ul className="divide-y divide-line rounded-md border border-line text-sm">
          {data.items.map((slot) => (
            <li key={slot.id} className="flex flex-wrap items-center gap-2 px-3 py-2">
              <span className="w-44 text-fg">{when(slot.starts_at)}</span>
              <span className="w-28 text-fg-muted">{slot.host?.name ?? "No host"}</span>
              {slot.open ? (
                data.can_edit ? (
                  <span className="flex items-center gap-2">
                    <Select className="w-56" value={accountId} onChange={(event) => setAccountId(event.target.value)} aria-label="Account to book">
                      <option value="">No account</option>
                      {(list?.items ?? []).filter((item) => item.account_id).map((item) => (
                        <option key={item.id} value={item.account_id!}>
                          {item.name}
                        </option>
                      ))}
                    </Select>
                    <Button variant="ghost" onClick={() => guarded(() => bookEventBoothTime(eventId, slot.id, { account_id: accountId || null }))}>
                      Book meeting
                    </Button>
                  </span>
                ) : (
                  <Badge tone="neutral">Open</Badge>
                )
              ) : (
                <>
                  <span className="min-w-0 flex-1 truncate">{slot.meeting_title}</span>
                  {slot.confirmed ? (
                    <Badge tone="success">Confirmed</Badge>
                  ) : data.can_edit ? (
                    <Button variant="ghost" onClick={() => guarded(() => confirmEventBoothMeeting(eventId, slot.id))}>
                      Confirm
                    </Button>
                  ) : (
                    <Badge tone="warning">Unconfirmed</Badge>
                  )}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { addEventBoothTime, bookEventBoothTime, confirmEventBoothMeeting, getGetEventBoothQueryKey, useGetEventBooth, useListEventAccounts } from "@/shared/api/generated/event-accounts/event-accounts";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { formatDateTime } from "@/shared/lib/format";
import { Badge, Button, EmptyState, ErrorState, Field, Input, Select, Skeleton, toast } from "@/shared/ui";

/** The booth schedule: times with a named host, the meetings booked into them, and the ones to confirm. Exported for the event page's Booth tab. */
export function BoothSchedule({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const { data, isLoading, isError } = useGetEventBooth(eventId);
  const { data: team } = useListTeamMembers();
  const { data: list } = useListEventAccounts(eventId);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [host, setHost] = useState("");
  // One choice per open time: picking an account for one time never changes the others.
  const [picks, setPicks] = useState<Record<string, string>>({});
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
      <p className="text-sm text-fg-muted" data-tour="event-booth-count">
        {data.meetings ?? 0} meeting{data.meetings === 1 ? "" : "s"} at this event
      </p>
      {data.unconfirmed ? <Badge tone="warning" className="self-start">{data.unconfirmed} meeting{data.unconfirmed === 1 ? "" : "s"} to confirm</Badge> : null}
      {data.can_edit ? (
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-[1fr_1fr_1fr_auto] lg:items-end" data-layout="booth-form">
          <Field label="Starts">
            <Input type="datetime-local" className="min-w-0" value={start} onChange={(event) => setStart(event.target.value)} />
          </Field>
          <Field label="Ends">
            <Input type="datetime-local" className="min-w-0" value={end} onChange={(event) => setEnd(event.target.value)} />
          </Field>
          <Field label="Host">
            <Select className="min-w-0" value={host} onChange={(event) => setHost(event.target.value)}>
              <option value="">No host yet</option>
              {(team ?? []).map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </Select>
          </Field>
          <Button variant="primary" className="sm:col-span-2 lg:col-span-1" disabled={!start || !end} onClick={() => guarded(() => addEventBoothTime(eventId, { starts_at: new Date(start).toISOString(), ends_at: new Date(end).toISOString(), host_user_id: host || null }))}>
            Add time
          </Button>
        </div>
      ) : null}
      {data.items.length === 0 ? (
        <EmptyState title="No booth times yet" description="Add the times someone will be at the booth, with a host for each." />
      ) : (
        <ul className="divide-y divide-line rounded-md border border-line text-sm">
          {data.items.map((slot) => (
            <li key={slot.id} className="flex flex-col gap-2 px-3 py-2.5 sm:flex-row sm:flex-wrap sm:items-center">
              <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-0.5 sm:min-w-[16rem]">
                <span className="font-medium text-fg">{formatDateTime(slot.starts_at)}</span>
                <span className="break-words text-fg-muted">{slot.host?.name ?? "No host"}</span>
              </div>
              {slot.open ? (
                data.can_edit ? (
                  <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                    <Select className="min-w-[12rem] flex-1" value={picks[slot.id] ?? ""} onChange={(event) => setPicks({ ...picks, [slot.id]: event.target.value })} aria-label="Account to book">
                      <option value="">No account</option>
                      {(list?.items ?? []).filter((item) => item.account_id).map((item) => (
                        <option key={item.id} value={item.account_id!}>
                          {item.name}
                        </option>
                      ))}
                    </Select>
                    <Button variant="ghost" onClick={() => guarded(() => bookEventBoothTime(eventId, slot.id, { account_id: picks[slot.id] || null }))}>
                      Book meeting
                    </Button>
                  </div>
                ) : (
                  <Badge tone="neutral" className="self-start">Open</Badge>
                )
              ) : (
                <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                  <span className="min-w-0 flex-1 break-words">{slot.meeting_title}</span>
                  {slot.confirmed ? (
                    <Badge tone="success">Confirmed</Badge>
                  ) : data.can_edit ? (
                    <Button variant="ghost" onClick={() => guarded(() => confirmEventBoothMeeting(eventId, slot.id))}>
                      Confirm
                    </Button>
                  ) : (
                    <Badge tone="warning">Unconfirmed</Badge>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

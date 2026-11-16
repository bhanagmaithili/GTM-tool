import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { approveEventPass, arrangeEventPass, confirmEventPass, declineEventPass, getListEventPassesQueryKey, nominateEventPass, setEventPassesIncluded, useListEventPasses } from "@/shared/api/generated/event-passes/event-passes";
import { isApiError } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { Badge, Button, EmptyState, ErrorState, Input, Skeleton, toast } from "@/shared/ui";

const LABEL: Record<string, string> = {
  nominated: "Nominated",
  approved_by_head_of_sales: "Approved by Head of Sales",
  approved_by_rakesh: "Approved: Marketing to arrange",
  arranged: "Arranged",
  confirmed_attending: "Confirmed attending",
  declined: "Declined",
};

/** Passes for an event: Sales nominates up to the package, the approvers say yes in turn, then Marketing arranges. Nothing is sent from here. */
export function PassesPanel({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const { data, isLoading, isError } = useListEventPasses(eventId);
  const [person, setPerson] = useState("");
  const [included, setIncluded] = useState<string | null>(null);
  const guarded = async (work: () => Promise<unknown>) => {
    try {
      await work();
      await queryClient.invalidateQueries({ queryKey: getListEventPassesQueryKey(eventId) });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    }
  };
  if (isLoading) return <Skeleton className="h-24" />;
  if (isError || !data) return <ErrorState title="Couldn't load the passes" />;
  return (
    <div className="flex flex-col gap-3" data-tour="event-passes">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={data.left ? "info" : "warning"} className="self-start">
          {data.used} of {data.included} passes used
        </Badge>
        {data.can_nominate ? (
          <div className="flex w-full min-w-0 flex-wrap items-center gap-2 sm:flex-1" data-layout="passes-nominate">
            <Input className="min-w-[12rem] flex-1" placeholder="Name a person to nominate" value={person} onChange={(event) => setPerson(event.target.value)} aria-label="Person to nominate" />
            <Button variant="primary" disabled={!person.trim()} onClick={() => guarded(async () => { await nominateEventPass(eventId, { person: person.trim() }); setPerson(""); })}>
              Nominate
            </Button>
          </div>
        ) : null}
      </div>
      {data.can_set_included ? (
        <form
          data-tour="event-passes-included"
          className="flex flex-wrap items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            const number = Number(included ?? data.included);
            if (Number.isInteger(number) && number >= 0 && number <= 1000) void guarded(async () => { await setEventPassesIncluded(eventId, { passes_included: number }); setIncluded(null); });
          }}
        >
          <label htmlFor="passes-included" className="text-sm text-fg-muted">Passes included in the package</label>
          <Input id="passes-included" type="number" min={0} max={1000} className="w-24" value={included ?? String(data.included)} onChange={(event) => setIncluded(event.target.value)} />
          <Button type="submit" size="sm" disabled={included === null || included === String(data.included)}>Save</Button>
        </form>
      ) : null}
      {data.items.length === 0 ? (
        <EmptyState title="No passes nominated" description="Nominate people from the event's accounts, up to the passes in the package." />
      ) : (
        <ul className="divide-y divide-line rounded-md border border-line text-sm">
          {data.items.map((item) => (
            <li key={item.id} className="flex flex-col gap-1 px-3 py-2">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="min-w-0 font-medium break-words text-fg">{item.person}</span>
                <span className="min-w-0 break-words text-fg-muted">{item.company_name}</span>
                {item.sponsored ? <Badge tone="info">Sponsored</Badge> : null}
                <Badge tone={item.state === "declined" ? "danger" : "neutral"}>{LABEL[item.state]}</Badge>
              </div>
              <div className="flex flex-wrap items-center gap-2 empty:hidden">
                {item.can_approve ? <Button variant="primary" onClick={() => guarded(() => approveEventPass(eventId, item.id, {}))}>Approve</Button> : null}
                {data.can_arrange && item.state === "approved_by_rakesh" ? <Button variant="ghost" onClick={() => guarded(() => arrangeEventPass(eventId, item.id, {}))}>Mark arranged</Button> : null}
                {data.can_arrange && item.state === "arranged" ? <Button variant="ghost" onClick={() => guarded(() => confirmEventPass(eventId, item.id, {}))}>Confirmed</Button> : null}
                {data.can_arrange && item.state !== "declined" && item.state !== "confirmed_attending" ? <Button variant="ghost" onClick={() => guarded(() => declineEventPass(eventId, item.id, {}))}>Decline</Button> : null}
              </div>
              <div className="text-xs break-words text-fg-muted">
                {item.history.map((line) => `${LABEL[line.state]} by ${line.actor?.name ?? "someone"}, ${formatDate(line.at)}`).join(" · ")}
              </div>
            </li>
          ))}
        </ul>
      )}
      {(data.suggestions ?? []).length ? <p className="text-xs text-fg-muted">{(data.suggestions ?? []).length} suggestions are shown for reference; nobody is nominated from them.</p> : null}
    </div>
  );
}

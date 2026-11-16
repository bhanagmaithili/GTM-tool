import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { approveEventPass, arrangeEventPass, confirmEventPass, declineEventPass, getListEventPassesQueryKey, nominateEventPass, setEventPassesIncluded, suggestEventPasses, useListEventPasses } from "@/shared/api/generated/event-passes/event-passes";
import { isApiError } from "@/shared/api/http";
import { useCan } from "@/shared/session/me";
import { Badge, Button, EmptyState, ErrorState, Input, Skeleton, toast } from "@/shared/ui";
import { SlotButton } from "../SlotRun";
import { suggestionText } from "../suggestionText";
import { historyLine, passStateLabel } from "./passStates";

/** Passes for an event: Sales nominates up to the package, the approvers say yes in turn, then Marketing arranges. Nothing is sent from here. */
export function PassesPanel({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const { data, isLoading, isError } = useListEventPasses(eventId);
  const maySuggest = useCan("manage_sourcing");
  const [person, setPerson] = useState("");
  const [included, setIncluded] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [declining, setDeclining] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const guarded = async (work: () => Promise<unknown>) => {
    try {
      await work();
      await queryClient.invalidateQueries({ queryKey: getListEventPassesQueryKey(eventId) });
      return true;
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
      return false;
    }
  };
  /** A change to one pass: only that pass's buttons are disabled while it saves. */
  const act = async (id: string, work: () => Promise<unknown>) => {
    setBusyId(id);
    const ok = await guarded(work);
    setBusyId(null);
    return ok;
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
      {maySuggest ? (
        <div data-tour="event-passes-suggest">
          <SlotButton slot="events.pass_suggestions" run={() => suggestEventPasses(eventId)} refresh={() => queryClient.invalidateQueries({ queryKey: getListEventPassesQueryKey(eventId) })} note="Asked. Suggestions show below when ready.">Suggest who gets a pass</SlotButton>
        </div>
      ) : null}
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
        <ul className="divide-y divide-line rounded-md border border-line text-sm" data-tour="event-pass-list">
          {data.items.map((item) => {
            const busy = busyId === item.id;
            const final = item.state === "declined" || item.state === "confirmed_attending";
            const mayDecline = !final && (item.can_decline ?? data.can_arrange);
            const confirming = declining === item.id;
            return (
              <li key={item.id} className="flex flex-col gap-1 px-3 py-2" data-pass-state={item.state} aria-busy={busy}>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="min-w-0 font-medium break-words text-fg">{item.person}</span>
                  <span className="min-w-0 break-words text-fg-muted">{item.company_name}</span>
                  <Badge tone={item.sponsored ? "info" : "neutral"}>{item.sponsored ? "Sponsored: not in the package" : "Included in the package"}</Badge>
                  <Badge tone={item.state === "declined" ? "danger" : "neutral"}>{passStateLabel(item.state)}</Badge>
                </div>
                <div className="flex flex-wrap items-center gap-2 empty:hidden" data-tour="event-pass-actions">
                  {item.can_approve ? <Button variant="primary" disabled={busy} onClick={() => act(item.id, () => approveEventPass(eventId, item.id, {}))}>Approve</Button> : null}
                  {data.can_arrange && item.state === "approved_by_rakesh" ? <Button variant="ghost" disabled={busy} onClick={() => act(item.id, () => arrangeEventPass(eventId, item.id, {}))}>Mark arranged</Button> : null}
                  {data.can_arrange && item.state === "arranged" ? <Button variant="ghost" disabled={busy} onClick={() => act(item.id, () => confirmEventPass(eventId, item.id, {}))}>Confirmed</Button> : null}
                  {mayDecline && !confirming ? <Button variant="ghost" disabled={busy} onClick={() => { setDeclining(item.id); setNote(""); }}>Decline</Button> : null}
                </div>
                {confirming ? (
                  <div className="flex flex-col gap-2 rounded-md border border-line bg-surface-overlay p-2" role="group" aria-label={`Decline ${item.person}'s pass`} data-layout="passes-decline-confirm">
                    <p className="text-sm text-fg">Decline {item.person}'s pass? It can't be undone, and the pass goes back to the package.</p>
                    <Input value={note} onChange={(event) => setNote(event.target.value)} maxLength={1000} placeholder="Note (optional)" aria-label="Note for declining (optional)" />
                    <div className="flex flex-wrap gap-2">
                      <Button variant="danger" disabled={busy} onClick={async () => { if (await act(item.id, () => declineEventPass(eventId, item.id, note.trim() ? { note: note.trim() } : {}))) setDeclining(null); }}>
                        {busy ? "Declining…" : "Yes, decline"}
                      </Button>
                      <Button variant="ghost" disabled={busy} onClick={() => setDeclining(null)}>Keep the pass</Button>
                    </div>
                  </div>
                ) : null}
                <ul className="flex flex-col gap-0.5 text-xs break-words text-fg-muted" aria-label="History">
                  {item.history.map((line, index) => (
                    <li key={index}>{historyLine(line)}{line.note ? `: ${line.note}` : ""}</li>
                  ))}
                </ul>
              </li>
            );
          })}
        </ul>
      )}
      {(data.suggestions ?? []).length ? (
        <div className="min-w-0 rounded-md border border-line bg-surface-overlay p-3" data-tour="event-pass-suggestions">
          <h3 className="text-sm font-medium text-fg">Suggested by the agent ({(data.suggestions ?? []).length})</h3>
          <p className="text-xs text-fg-muted">For reference only: nobody is nominated from these. Name a person above to nominate.</p>
          <ul className="mt-2 flex flex-col gap-1.5 text-sm">
            {(data.suggestions ?? []).map((one, index) => {
              const line = suggestionText(one as Record<string, unknown>);
              return <li key={index} className="min-w-0 break-words"><span className="font-medium text-fg">{line.name}</span>{line.detail ? <span className="block text-xs text-fg-muted">{line.detail}</span> : null}</li>;
            })}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

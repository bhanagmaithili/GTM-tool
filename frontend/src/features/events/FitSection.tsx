import { useQueryClient } from "@tanstack/react-query";

import { getGetEventFitQueryKey, scoreEventFit, useGetEventFit } from "@/shared/api/generated/event-accounts/event-accounts";
import { useCan } from "@/shared/session/me";
import { FitPanel } from "./FitPanel";
import { SlotButton } from "./SlotRun";
import { useSlotReady } from "./slotHooks";

/** The event's fit summary with its Run button. Big events are scored 50 participants at a time and merged into this one summary. Nothing here changes an account or an owner. */
export function FitSection({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const mayRun = useCan("manage_sourcing");
  const { data, isError } = useGetEventFit(eventId, { query: { refetchInterval: (query) => (query.state.data?.running ? 6000 : false) } });
  const { ready } = useSlotReady("events.fit_score");
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGetEventFitQueryKey(eventId) });
  return (
    <div className="flex min-w-0 flex-col gap-3">
      {mayRun ? (
        <div data-tour="event-fit-run">
          <SlotButton slot="events.fit_score" run={() => scoreEventFit(eventId)} refresh={refresh} disabled={data?.running} note="Asked. The summary updates here when it is ready.">{data?.scored ? "Re-run fit score" : "Run fit score"}</SlotButton>
        </div>
      ) : null}
      {isError ? <p role="alert" className="text-sm text-danger">The fit summary didn't load. Reload the page to try again.</p> : null}
      {data?.running ? (
        <div role="status" className="min-w-0 text-sm text-fg-muted" data-testid="fit-progress">
          <p className="break-words">Scoring part {Math.min((data.parts_done ?? 0) + 1, data.parts_total ?? 1)} of {data.parts_total ?? 1}, 50 participants at a time. The summary below grows as each part lands.</p>
          <progress className="mt-1.5 h-1.5 w-full accent-accent" aria-label="Scoring progress" value={data.parts_done ?? 0} max={Math.max(1, data.parts_total ?? 1)} />
        </div>
      ) : null}
      {!data?.running && data?.run_status === "failed" && data.run_error ? <p role="alert" className="min-w-0 text-sm break-words text-danger">The last scoring run failed: {data.run_error}{data.scored ? " The summary below is from the part that finished." : ""}</p> : null}
      {data && (data.scored || data.running) && data.summary && Object.keys(data.summary).length + (data.accounts?.length ?? 0) > 0 ? <FitPanel fit={data} /> : null}
      {data && !data.scored && !data.running ? (
        <div className="min-w-0 rounded-md border border-dashed border-line p-3 text-sm text-fg-muted" data-testid="fit-empty">
          <p className="break-words">No fit summary yet. Running the fit score rates every account on the event's list against our profile, names the best motion for each and says whether the right person is going. It changes no account and no owner.</p>
          {!mayRun ? <p className="mt-1 break-words">Someone who manages sourcing runs it.</p> : null}
          {mayRun && !ready ? <p className="mt-1 break-words">The agent is not set up yet, so the button stays off until an admin turns it on in Settings.</p> : null}
        </div>
      ) : null}
    </div>
  );
}

import { useQueryClient } from "@tanstack/react-query";

import { getGetEventFitQueryKey, scoreEventFit, useGetEventFit } from "@/shared/api/generated/event-accounts/event-accounts";
import { useCan } from "@/shared/session/me";
import { FitSummary } from "./FitSummary";
import { SlotButton } from "./SlotRun";

/** The event's fit summary with its Run button. Big events are scored 50 participants at a time and merged into this one summary. Nothing here changes an account or an owner. */
export function FitSection({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const mayRun = useCan("manage_sourcing");
  const { data } = useGetEventFit(eventId, { query: { refetchInterval: (query) => (query.state.data?.running ? 6000 : false) } });
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGetEventFitQueryKey(eventId) });
  return (
    <div className="flex min-w-0 flex-col gap-3">
      {mayRun ? (
        <div data-tour="event-fit-run">
          <SlotButton slot="events.fit_score" run={() => scoreEventFit(eventId)} refresh={refresh} disabled={data?.running} note="Asked. The summary updates here when it is ready.">Run fit score</SlotButton>
        </div>
      ) : null}
      {data?.running ? <p role="status" className="min-w-0 text-sm text-fg-muted">Scoring part {Math.min((data.parts_done ?? 0) + 1, data.parts_total ?? 1)} of {data.parts_total ?? 1}, 50 participants at a time. The summary below grows as each part lands.</p> : null}
      {!data?.running && data?.run_status === "failed" && data.run_error ? <p role="alert" className="min-w-0 text-sm break-words text-danger">The last scoring run failed: {data.run_error}</p> : null}
      <FitSummary summary={data?.summary} />
      {data?.recommendation ? <p className="min-w-0 text-sm break-words whitespace-pre-line text-fg"><span className="text-fg-muted">Recommendation: </span>{data.recommendation}</p> : null}
    </div>
  );
}

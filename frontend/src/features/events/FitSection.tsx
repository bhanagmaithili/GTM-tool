import { useQueryClient } from "@tanstack/react-query";

import { getGetEventFitQueryKey, useGetEventFit } from "@/shared/api/generated/event-accounts/event-accounts";
import { getGetEventFitResearchQueryKey, runEventFitCheck, useGetEventFitResearch } from "@/shared/api/generated/events/events";
import { useCan } from "@/shared/session/me";
import { FitPanel } from "./FitPanel";
import { FitResearchPanel } from "./FitResearchPanel";
import { SlotButton } from "./SlotRun";
import { useSlotReady } from "./slotHooks";

/** The event's fit summary: one Run fit check button (Re-run once there is a result), the research agent's verdict and evidence, and an earlier fit score if the event has one. Nothing here changes an account or an owner. */
export function FitSection({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const mayRun = useCan("manage_sourcing");
  const { data, isError } = useGetEventFit(eventId, { query: { refetchInterval: (query) => (query.state.data?.running ? 6000 : false) } });
  const research = useGetEventFitResearch(eventId, { query: { refetchInterval: (query) => (query.state.data?.running ? 6000 : false) } });
  const { ready } = useSlotReady("events.fit_research");
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGetEventFitResearchQueryKey(eventId) });
  const found = research.data;
  void getGetEventFitQueryKey;
  return (
    <div className="flex min-w-0 flex-col gap-3">
      {mayRun ? (
        <div data-tour="event-fit-run">
          <SlotButton slot="events.fit_research" run={() => runEventFitCheck(eventId)} refresh={refresh} disabled={found?.running} note="Asked. The summary updates here when it is ready.">{found?.exists ? "Re-run" : "Run fit check"}</SlotButton>
        </div>
      ) : null}
      {isError || research.isError ? <p role="alert" className="text-sm text-danger">The fit summary didn't load. Reload the page to try again.</p> : null}
      {found?.running ? <p role="status" className="min-w-0 text-sm text-fg-muted" data-testid="fit-progress">The research agent is looking at past editions. The summary shows here when it is ready.</p> : null}
      {!found?.running && found?.run_status === "failed" && found.run_error ? <p role="alert" className="min-w-0 text-sm break-words text-danger">The last fit check failed: {found.run_error}{found.exists ? " The summary below is from the earlier check." : ""}</p> : null}
      {found?.exists ? <FitResearchPanel fit={found} /> : null}
      {data?.running ? (
        <div role="status" className="min-w-0 text-sm text-fg-muted" data-testid="fit-old-progress">
          <p className="break-words">An earlier fit score is still running: part {Math.min((data.parts_done ?? 0) + 1, data.parts_total ?? 1)} of {data.parts_total ?? 1}.</p>
        </div>
      ) : null}
      {data && (data.scored || data.running) && data.summary && Object.keys(data.summary).length + (data.accounts?.length ?? 0) > 0 ? (
        <div className="min-w-0" data-testid="fit-earlier">
          <h4 className="mb-1 text-xs font-medium text-fg-muted">Earlier fit score (retired: it rated only the companies the sweep found)</h4>
          <FitPanel fit={data} />
        </div>
      ) : null}
      {found && !found.exists && !found.running && !(data?.scored) ? (
        <div className="min-w-0 rounded-md border border-dashed border-line p-3 text-sm text-fg-muted" data-testid="fit-empty">
          <p className="break-words">No fit summary yet. Run fit check asks the research agent, from the event's name and website, who took part in past editions, how strong the evidence is for each company and whether Beacon's customers and targets are among them. It adds no accounts and sends nothing.</p>
          {!mayRun ? <p className="mt-1 break-words">Someone who manages sourcing runs it.</p> : null}
          {mayRun && !ready ? <p className="mt-1 break-words">The agent is not set up yet, so the button stays off until an admin turns it on in Settings.</p> : null}
        </div>
      ) : null}
    </div>
  );
}

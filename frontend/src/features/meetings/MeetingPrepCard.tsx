import { useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, RefreshCw, Sparkles } from "lucide-react";
import { useState } from "react";

import { Cites, Points, SourceLink, Sources } from "@/features/research/Citations";
import { PrepNotes } from "@/features/research/PrepNotes";
import {
  getGetMeetingPrepQueryKey,
  getMeetingPrepContext,
  removeMeetingPrepNotes,
  saveMeetingPrepNotes,
  startMeetingPrep,
  useGetMeetingPrep,
} from "@/shared/api/generated/meetings/meetings";
import type { MeetingPrepView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader, Skeleton, Spinner, Tooltip, toast } from "@/shared/ui";
import { MeetingPrepDetail } from "./MeetingPrepDetail";

interface Props {
  meetingId: string;
  canPrepare: boolean;
  /** The Deal Assistant has written a brief, so this card keeps to the rep's own notes. */
  briefed: boolean;
}

/** The fallback for a meeting with no brief from the Deal Assistant: the summary to read first, who's in the room, their
 * situation and the pains to test, then the plan. Facts are numbered to their sources; pains are hypotheses. It's prepared
 * when someone asks (each run costs AI, and admins see every one in Settings → AI usage). A rep can keep their own notes
 * beside it, pasted in. */
export function MeetingPrepCard({ meetingId, canPrepare, briefed }: Props) {
  const queryClient = useQueryClient();
  const prep = useGetMeetingPrep(meetingId, { query: { refetchInterval: (query) => (query.state.data?.run?.status === "running" ? 5000 : false) } });
  const [showSources, setShowSources] = useState(false);
  const [plan, setPlan] = useState(true);
  const [earlier, setEarlier] = useState(false);
  const view = prep.data;
  const running = view?.run?.status === "running";
  const show = (next: MeetingPrepView) => queryClient.setQueryData(getGetMeetingPrepQueryKey(meetingId), next);

  const prepare = () =>
    startMeetingPrep(meetingId)
      .then(() => void queryClient.invalidateQueries({ queryKey: getGetMeetingPrepQueryKey(meetingId) }))
      .catch((error: unknown) => toast.error(isApiError(error) ? error.message : "Couldn't prepare the meeting"));

  if (prep.isLoading) return <Skeleton className="h-48" />;
  if (!view) return null;
  const brief = view.brief;
  const sources = new Map(view.sources.map((source) => [source.n, source]));

  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex flex-wrap items-center gap-x-2">
            <span className="inline-flex items-center gap-2">
              <ClipboardCheck aria-hidden className="size-4 text-fg-muted" /> {briefed ? "Your prep notes" : "Meeting prep"}
            </span>
            <span className="text-xs font-normal text-fg-subtle">
              {briefed ? "" : view.prepared_at ? [`Prepared ${formatRelative(view.prepared_at)}`, `${view.sources.length} sources`].join(" · ") : "If the Deal Assistant hasn't written a brief"}
            </span>
          </span>
        }
        actions={
          canPrepare && !briefed ? (
            <Tooltip content="The CRM's own AI, not the Deal Assistant. It researches every attendee and builds on what the agents know: a minute or three and roughly $0.50 of AI, counted to your monthly allowance">
              <Button size="sm" variant="ghost" loading={running} disabled={running} onClick={() => void prepare()}>
                {brief ? <RefreshCw /> : <Sparkles />} {running ? "Preparing…" : brief ? "Prepare again" : "Prepare"}
              </Button>
            </Tooltip>
          ) : null
        }
      />
      <CardBody className="flex flex-col gap-4">
        {running ? (
          <p className="flex items-center gap-2 rounded-md bg-surface-raised px-3 py-2 text-sm text-fg-muted">
            <Spinner className="size-4" /> Researching each attendee and pulling together what we know. A minute or three; you can keep working.
          </p>
        ) : null}
        {view.run?.status === "failed" && !running ? <p className="rounded-md bg-danger/10 px-3 py-2 text-sm text-danger">The last prep didn't finish: {view.run.error}</p> : null}
        {!brief && !running && !view.notes && !briefed && view.run?.status !== "failed" ? <p className="text-sm text-fg-muted">No prep yet.</p> : null}
        <PrepNotes
          notes={view.notes}
          save={(text) => saveMeetingPrepNotes(meetingId, { text }).then(show)}
          remove={() => removeMeetingPrepNotes(meetingId).then(show)}
          context={() => getMeetingPrepContext(meetingId)}
          canEdit={canPrepare}
        />

        {briefed && brief ? (
          <button type="button" className="self-start text-xs font-medium text-accent hover:underline" aria-expanded={earlier} onClick={() => setEarlier(!earlier)}>
            {earlier ? "Hide the earlier prep" : "The prep written before the brief"}
          </button>
        ) : null}
        {brief && (!briefed || earlier) ? (
          <>
            <div className="grid gap-2 rounded-lg border border-accent/30 bg-accent/5 px-3.5 py-3 text-sm sm:grid-cols-2">
              <div className="sm:col-span-2">
                <p className="text-xs font-medium text-accent">Why they took the meeting</p>
                <Points claims={brief.why_they_came} sources={sources} />
              </div>
              <div>
                <p className="text-xs font-medium text-fg-muted">The goal</p>
                <p className="text-fg">{brief.goal}</p>
              </div>
              <div>
                <p className="text-xs font-medium text-fg-muted">The one thing to learn</p>
                <p className="text-fg">{brief.learn}</p>
              </div>
              <div className="sm:col-span-2">
                <p className="text-xs font-medium text-fg-muted">Biggest risk</p>
                <p className="text-fg">{brief.risk}</p>
              </div>
            </div>

            {brief.attendees.length ? (
              <section className="flex flex-col gap-2">
                <h3 className="text-xs font-medium text-fg-muted">Who's in the room</h3>
                <ul className="grid gap-2 sm:grid-cols-2">
                  {brief.attendees.map((person) => {
                    const record = person.prospect ? sources.get(person.prospect) : undefined;
                    return (
                      <li key={person.name} className="flex flex-col gap-1 rounded-lg border border-line px-3 py-2.5 text-sm">
                        <p>
                          {record ? (
                            <SourceLink source={record} className="font-medium text-fg hover:underline">
                              {person.name}
                            </SourceLink>
                          ) : (
                            <span className="font-medium text-fg">{person.name}</span>
                          )}
                          <span className="text-fg-muted"> · {person.role}</span>
                        </p>
                        <Points claims={person.background} sources={sources} />
                        {person.told_us.length ? (
                          <div className="text-fg-muted">
                            Told us:{" "}
                            {person.told_us.map((claim, index) => (
                              <span key={index}>
                                “{claim.text}”
                                <Cites cites={claim.cites} sources={sources} />{" "}
                              </span>
                            ))}
                          </div>
                        ) : null}
                        {person.focus ? <p className="text-fg-muted">Focus: {person.focus}</p> : null}
                      </li>
                    );
                  })}
                </ul>
                {brief.missing_roles.length ? (
                  <div className="text-sm">
                    <p className="text-xs font-medium text-warning">Not in the room yet</p>
                    <ul className="list-disc pl-4 text-fg-muted marker:text-fg-subtle">
                      {brief.missing_roles.map((role) => (
                        <li key={role}>{role}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </section>
            ) : null}

            {brief.situation.length ? (
              <section className="flex flex-col gap-1">
                <h3 className="text-xs font-medium text-fg-muted">Their situation</h3>
                <Points claims={brief.situation} sources={sources} />
              </section>
            ) : null}

            {brief.hypotheses.length ? (
              <section className="flex flex-col gap-1.5">
                <h3 className="text-xs font-medium text-fg-muted">Pains to test (hypotheses, not facts)</h3>
                {brief.hypotheses.map((item, index) => (
                  <div key={index} className="text-sm">
                    <p className="text-fg-muted">
                      Seen: {item.evidence[0]?.text}
                      {item.evidence[0] ? <Cites cites={item.evidence[0].cites} sources={sources} /> : null}
                    </p>
                    <p className="text-fg">Suspect: {item.pain}</p>
                    <p className="text-fg-muted">Test with: {item.test}</p>
                  </div>
                ))}
              </section>
            ) : null}

            {plan ? (
              <div className="border-t border-line-subtle pt-3">
                <MeetingPrepDetail brief={brief} sources={sources} />
              </div>
            ) : null}
            <div className="flex flex-wrap items-center gap-3 border-t border-line-subtle pt-3">
              <button type="button" className="text-xs font-medium text-accent hover:underline" aria-expanded={plan} onClick={() => setPlan(!plan)}>
                {plan ? "Hide the plan" : "Agenda, discovery, demo, objections and proof"}
              </button>
              {view.sources.length ? (
                <button type="button" className="text-xs font-medium text-accent hover:underline" aria-expanded={showSources} onClick={() => setShowSources(!showSources)}>
                  {showSources ? "Hide sources" : `Sources (${view.sources.length})`}
                </button>
              ) : null}
            </div>
            {showSources ? <Sources sources={view.sources} /> : null}
          </>
        ) : null}
      </CardBody>
    </Card>
  );
}

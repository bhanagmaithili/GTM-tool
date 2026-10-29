import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Copy, RefreshCw, Sparkles } from "lucide-react";
import { useState } from "react";

import { Cites, Points, Sources } from "@/features/research/Citations";
import { PrepNotes } from "@/features/research/PrepNotes";
import {
  getCallPrepContext,
  getGetCallPrepQueryKey,
  removeCallPrepNotes,
  saveCallPrepNotes,
  startCallPrep,
  useGetCallPrep,
} from "@/shared/api/generated/calls/calls";
import type { CallPrepView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { Button, Skeleton, Spinner, Tag, Tooltip, toast } from "@/shared/ui";
import { LastTime, More } from "./CallPrepMore";

const KIND = { poke: "Poke", qualify: "Qualify", discovery: "Discover" } as const;

function Say({ label, text, copyable }: { label: string; text: string; copyable?: boolean }) {
  if (!text) return null;
  return (
    <div className="flex flex-col gap-0.5">
      <h4 className="flex items-center justify-between text-xs font-medium text-fg-muted">
        {label}
        {copyable ? (
          <button type="button" aria-label={`Copy the ${label.toLowerCase()}`} className="hover:text-fg" onClick={() => void navigator.clipboard.writeText(text).then(() => toast.success(`${label} copied`))}>
            <Copy className="size-3" />
          </button>
        ) : null}
      </h4>
      <p className="rounded-md border-l-2 border-accent bg-surface-raised px-2.5 py-1.5 text-fg">{text}</p>
    </div>
  );
}

/** The researched prep for this call: what to glance at when it connects, more on request, every fact numbered to its source.
 * Nothing is prepared on its own: each prep costs AI, so the rep asks for it (and admins see every run in Settings → AI usage).
 * A rep can keep their own notes beside it instead, pasted from wherever they gathered them. */
export function CallPrep({ prospectId, now }: { prospectId: string; now: Date }) {
  const queryClient = useQueryClient();
  const prep = useGetCallPrep(prospectId, { query: { refetchInterval: (query) => (query.state.data?.run?.status === "running" ? 4000 : false) } });
  const [more, setMore] = useState(false);
  const [showSources, setShowSources] = useState(false);
  const [blocked, setBlocked] = useState<string | null>(null);

  const prepare = () =>
    startCallPrep(prospectId)
      .then(() => void queryClient.invalidateQueries({ queryKey: getGetCallPrepQueryKey(prospectId) }))
      .catch((error: unknown) => {
        const message = isApiError(error) ? error.message : "Couldn't prepare the call.";
        setBlocked(message);
        toast.error(message);
      });

  const view = prep.data;
  const running = view?.run?.status === "running";
  const show = (next: CallPrepView) => queryClient.setQueryData(getGetCallPrepQueryKey(prospectId), next);

  if (prep.isLoading) return <Skeleton className="h-40" />;
  if (!view) return null;
  const notes = (
    <PrepNotes
      notes={view.notes}
      save={(text) => saveCallPrepNotes(prospectId, { text }).then(show)}
      remove={() => removeCallPrepNotes(prospectId).then(show)}
      context={() => getCallPrepContext(prospectId)}
      canEdit
      now={now}
    />
  );
  const brief = view.brief;
  const sources = new Map(view.sources.map((source) => [source.n, source]));

  if (!brief) {
    if (running) {
      return (
        <div className="flex flex-col gap-2 rounded-lg border border-line px-3 py-3 text-fg-muted">
          <span className="flex items-center gap-2">
            <Spinner className="size-4" /> Preparing this call: what we know about them, earlier conversations, and a quick search. About a minute.
          </span>
          <Skeleton className="h-20" />
        </div>
      );
    }
    return (
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-dashed border-line px-3 py-2.5">
          <Sparkles aria-hidden className="size-4 text-accent" />
          <span className="min-w-0 flex-1 text-fg-muted">{blocked ?? (view.run?.status === "failed" ? `The prep didn't finish: ${view.run.error}` : "No prep yet.")}</span>
          {blocked ? null : (
            <Tooltip content="Researches them and builds on what we know: about a minute and roughly $0.30 of AI, counted to your monthly allowance">
              <Button size="sm" onClick={() => void prepare()}>
                <Sparkles /> Prepare the call
              </Button>
            </Tooltip>
          )}
        </div>
        {notes}
      </div>
    );
  }

  const follow = brief.call_type === "follow_up";
  return (
    <section className="flex flex-col gap-3" aria-label="Call prep">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Tag color={follow ? "purple" : "blue"}>{follow ? `Follow-up · call ${brief.call_number}` : brief.call_number > 1 ? `Call ${brief.call_number} · not reached yet` : "First call"}</Tag>
        <span className="text-xs text-fg-subtle">{view.prepared_at ? `Prepared ${formatRelative(view.prepared_at, now)}` : ""}</span>
        {running ? (
          <span className="inline-flex items-center gap-1 text-xs text-fg-subtle">
            <Spinner className="size-3" /> Updating with their latest
          </span>
        ) : (
          <Tooltip content={view.fresh ? "Prepare it again from the latest (about $0.30 of AI)" : "They've done something new since: prepare it again (about $0.30 of AI)"}>
            <button type="button" className="ml-auto inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg" onClick={() => void prepare()}>
              <RefreshCw className="size-3" /> {view.fresh ? "Refresh" : "Update"}
            </button>
          </Tooltip>
        )}
      </div>

      {notes}
      <div className="font-medium text-fg">
        <Points claims={brief.glance} sources={sources} />
      </div>
      {brief.goal ? <p className="text-fg-muted">Goal: {brief.goal}</p> : null}
      {follow && brief.last_time ? <LastTime last={brief.last_time} sources={sources} /> : null}
      {brief.guardrails.length ? (
        <div className="flex items-start gap-2 rounded-md bg-warning/10 px-2.5 py-1.5 text-fg">
          <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0 text-warning" />
          <Points claims={brief.guardrails} sources={sources} />
        </div>
      ) : null}

      <p className="text-xs text-fg-subtle">Suggested words. The numbered facts link to their sources.</p>
      <Say label="Opener" text={brief.opener} copyable />
      <Say label="The problem" text={brief.problem} />
      {brief.questions.length ? (
        <div className="flex flex-col gap-1">
          <h4 className="text-xs font-medium text-fg-muted">Ask</h4>
          <ul className="flex flex-col gap-1">
            {brief.questions.map((question) => (
              <li key={question.ask} className="flex items-start gap-1.5 text-fg">
                <Tag>{KIND[question.kind]}</Tag>
                <span className="min-w-0 flex-1">{question.ask}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {brief.objections.length ? (
        <div className="flex flex-col gap-1.5">
          <h4 className="text-xs font-medium text-fg-muted">If they say</h4>
          {brief.objections.map((objection) => (
            <div key={objection.they_say}>
              <p className="font-medium text-fg">“{objection.they_say}”</p>
              <p className="text-fg-muted">
                {objection.respond}
                {objection.then_ask ? <span className="text-fg"> {objection.then_ask}</span> : null}
                <Cites cites={objection.cites} sources={sources} />
              </p>
            </div>
          ))}
        </div>
      ) : null}
      <Say label="The ask" text={brief.ask} />

      {more ? (
        <More brief={brief} sources={sources} />
      ) : brief.talking_points.length || brief.battle_cards.length || brief.voicemail ? (
        <Button size="sm" variant="ghost" className="self-start" onClick={() => setMore(true)}>
          Talking points{brief.battle_cards.length ? ", battle cards" : ""} and voicemail
        </Button>
      ) : null}
      {view.sources.length ? (
        <div>
          <button type="button" className="text-xs font-medium text-accent hover:underline" aria-expanded={showSources} onClick={() => setShowSources(!showSources)}>
            {showSources ? "Hide sources" : `Sources (${view.sources.length})`}
          </button>
          {showSources ? (
            <div className="mt-2">
              <Sources sources={view.sources} />
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

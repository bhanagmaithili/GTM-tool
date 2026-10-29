import { useQueryClient } from "@tanstack/react-query";
import { BrainCircuit, Copy, ListPlus, RefreshCw, TrendingDown, TrendingUp } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Cites, Part, Points, SourceLink, Sources } from "@/features/research/Citations";
import { snoozeTo } from "@/features/tasks/taskDue";
import { useRefreshTasks } from "@/features/tasks/useTaskActions";
import { getGetAccountSignalsQueryKey, useGetAccountResearch } from "@/shared/api/generated/accounts/accounts";
import type { AccountResearch as Legacy } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { createTask } from "@/shared/api/legacyWork";
import { formatRelative } from "@/shared/lib/format";
import { usePreference } from "@/shared/session/preferences";
import { Button, Card, CardBody, CardHeader, Skeleton, Spinner, Tag, Tooltip, toast, type TagColor } from "@/shared/ui";
import { ResearchGlance } from "./ResearchGlance";
import { useRefreshAccounts } from "./useRefreshAccounts";

const FIT: Record<string, [string, TagColor]> = {
  strong: ["Strong fit", "green"],
  possible: ["Possible fit", "blue"],
  weak: ["Weak fit", "amber"],
  not_a_fit: ["Not a fit", "red"],
};
/** Research from before sources: shown until the account is researched again. */
function LegacyBody({ r }: { r: Legacy }) {
  return (
    <div className="flex flex-col gap-3">
      <p className="rounded-md bg-surface-raised px-3 py-2 text-xs text-fg-muted">This is the earlier research, without sources. Research again for a brief that cites every point.</p>
      {r.overview ? (
        <Part title="What they do">
          <p className="text-sm text-fg">{r.overview}</p>
        </Part>
      ) : null}
      {r.opener ? (
        <Part title="Opener">
          <p className="text-sm text-fg">{r.opener}</p>
        </Part>
      ) : null}
      {r.approach ? (
        <Part title="How to approach them">
          <p className="text-sm text-fg">{r.approach}</p>
        </Part>
      ) : null}
    </div>
  );
}

interface Props {
  account: { id: string; name: string };
  /** Anyone on the team (not view-as) may turn a next step into a task. */
  canAct: boolean;
  onResearch?: () => void;
  researching?: boolean;
}

/** The AI's research on the account, every point numbered to the web pages, CRM records and Beacon knowledge it rests on. */
export function AccountResearch({ account, canAct, onResearch, researching }: Props) {
  const queryClient = useQueryClient();
  const refresh = useRefreshAccounts();
  const research = useGetAccountResearch(account.id, { query: { refetchInterval: (query) => (query.state.data?.run?.status === "running" ? 5000 : false) } });
  const refreshTasks = useRefreshTasks();
  const [morningHour] = usePreference("tasks.morning_hour", 9);
  const [more, setMore] = useState(false);
  const [showSources, setShowSources] = useState(false);
  const [tasked, setTasked] = useState<Set<string>>(new Set());
  const status = research.data?.run?.status;
  const was = useRef(status);

  // A run that just finished filled in fields on the account and its signals: show them.
  useEffect(() => {
    if (was.current === "running" && status && status !== "running") {
      refresh(account.id);
      void queryClient.invalidateQueries({ queryKey: getGetAccountSignalsQueryKey(account.id) });
      if (status === "ready") toast.success("Research is ready", { description: `${account.name}, with its sources.` });
    }
    was.current = status;
  }, [status, account.id, account.name, refresh, queryClient]);

  if (research.isLoading) return <Skeleton className="h-40" />;
  const view = research.data;
  if (!view) return null;
  const { brief, run, legacy } = view;
  const running = run?.status === "running" || researching;
  if (!brief && !legacy && !run) return null;

  const sources = new Map(view.sources.map((source) => [source.n, source]));
  const fit = brief ? FIT[brief.verdict.fit] : null;
  const addTask = async (step: string) => {
    try {
      await createTask({ entity_type: "company", entity_id: account.id, title: step, due_at: snoozeTo("tomorrow", new Date(), morningHour).toISOString() });
      setTasked(new Set([...tasked, step]));
      refreshTasks();
      toast.success("Task added for tomorrow morning", { description: `On ${account.name}, for you.` });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The task wasn't added");
    }
  };

  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="inline-flex items-center gap-2">
              <BrainCircuit aria-hidden className="size-4 text-fg-muted" /> Research
            </span>
            {brief && fit ? (
              <Tooltip content={`ICP fit ${brief.verdict.score}/10, ${brief.verdict.confidence} confidence`}>
                <span>
                  <Tag color={fit[1]}>
                    {fit[0]} · {brief.verdict.score}/10
                  </Tag>
                </span>
              </Tooltip>
            ) : null}
            <span className="text-xs font-normal text-fg-subtle">
              {brief
                ? [view.researched_at ? formatRelative(view.researched_at) : "", run?.requested_by ? `for ${run.requested_by.name}` : "", `${view.sources.length} sources`].filter(Boolean).join(" · ")
                : ""}
            </span>
          </span>
        }
        actions={
          onResearch ? (
            <Tooltip content="Claude researches the web, our CRM history and Beacon's knowledge; no Apollo or Hunter credits">
              <Button size="sm" variant="ghost" loading={running} disabled={running} onClick={onResearch}>
                <RefreshCw /> {running ? "Researching…" : brief || legacy ? "Research again" : "Research"}
              </Button>
            </Tooltip>
          ) : null
        }
      />
      <CardBody className="flex flex-col gap-4">
        {running ? (
          <p className="flex items-center gap-2 rounded-md bg-surface-raised px-3 py-2 text-sm text-fg-muted">
            <Spinner className="size-4" /> Searching the web, reading their site and news, and going through our history with them. About a minute or two; you can keep working.
          </p>
        ) : null}
        {run?.status === "failed" && !running ? <p className="rounded-md bg-danger/10 px-3 py-2 text-sm text-danger">The last research didn't finish: {run.error}</p> : null}

        {brief ? (
          <>
            <Points claims={brief.thesis} sources={sources} />
            <ResearchGlance brief={brief} sources={sources} />
            {more ? (
              <div className="flex flex-col gap-4 border-t border-line-subtle pt-3">
                {brief.why_now.length ? (
                  <Part title="Why now">
                    <Points claims={brief.why_now} sources={sources} />
                  </Part>
                ) : null}
                {brief.signals.length ? (
                  <Part title="Buying signals">
                    <ul className="flex flex-col gap-1.5">
                      {brief.signals.map((signal, index) => (
                        <li key={index} className="flex items-start gap-2 text-sm">
                          {signal.direction === "for" ? (
                            <TrendingUp aria-label="For" className="mt-0.5 size-4 shrink-0 text-success" />
                          ) : (
                            <TrendingDown aria-label="Against" className="mt-0.5 size-4 shrink-0 text-danger" />
                          )}
                          <span className="min-w-0 flex-1">
                            <span className="font-medium text-fg">{signal.title}</span>
                            {signal.when ? <span className="text-fg-subtle"> · {signal.when}</span> : null}
                            <Cites cites={signal.cites} sources={sources} />
                            <span className="block text-fg-muted">{signal.detail}</span>
                          </span>
                        </li>
                      ))}
                    </ul>
                  </Part>
                ) : null}
                {brief.beacon_angle.length ? (
                  <Part title="Beacon angle">
                    <Points claims={brief.beacon_angle} sources={sources} />
                  </Part>
                ) : null}
                <Part title="How to approach them">
                  <div className="flex flex-col gap-2">
                    {brief.approach.opener ? (
                      <div className="flex items-start gap-2 rounded-md border-l-2 border-accent bg-surface-raised px-3 py-2 text-sm text-fg">
                        <span className="min-w-0 flex-1">{brief.approach.opener}</span>
                        <button
                          type="button"
                          aria-label="Copy the opener"
                          className="rounded p-0.5 text-fg-muted hover:text-fg"
                          onClick={() => void navigator.clipboard.writeText(brief.approach.opener).then(() => toast.success("Opener copied"))}
                        >
                          <Copy className="size-3.5" />
                        </button>
                      </div>
                    ) : null}
                    {brief.approach.who_first.length ? (
                      <ul className="flex flex-col gap-1">
                        {brief.approach.who_first.map((contact, index) => {
                          const person = contact.prospect ? sources.get(contact.prospect) : undefined;
                          return (
                            <li key={index} className="text-sm">
                              <span className="font-medium text-fg">{contact.role}</span>
                              {person ? (
                                <>
                                  {" · "}
                                  <SourceLink source={person} className="text-accent hover:underline">
                                    {person.title}
                                  </SourceLink>
                                </>
                              ) : null}
                              <span className="text-fg-muted"> · {contact.why}</span>
                            </li>
                          );
                        })}
                      </ul>
                    ) : null}
                    {brief.approach.channels ? <p className="text-sm text-fg-muted">{brief.approach.channels}</p> : null}
                    {brief.approach.next_steps.length ? (
                      <ul className="flex flex-col gap-1">
                        {brief.approach.next_steps.map((step) => (
                          <li key={step} className="flex items-start gap-2 text-sm text-fg">
                            <span aria-hidden className="mt-2 size-1 shrink-0 rounded-full bg-fg-subtle" />
                            <span className="min-w-0 flex-1">{step}</span>
                            {canAct ? (
                              <Button size="sm" variant="ghost" className="-my-1 shrink-0" disabled={tasked.has(step)} onClick={() => void addTask(step)}>
                                <ListPlus /> {tasked.has(step) ? "Added" : "Task"}
                              </Button>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                </Part>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Part title="What we've tried">
                    <Points claims={brief.outbound_summary} sources={sources} empty="No outreach recorded yet." />
                  </Part>
                  <Part title="What reps heard">
                    <Points claims={brief.rep_feedback} sources={sources} empty="No call or meeting notes yet." />
                  </Part>
                </div>
                <Part title="About the company">
                  <Points claims={brief.about} sources={sources} empty="Nothing found." />
                </Part>
                {brief.implementation.length ? (
                  <Part title="Their implementations">
                    <Points claims={brief.implementation} sources={sources} />
                  </Part>
                ) : null}
                {brief.competitors.length ? (
                  <Part title="Competitors and tools">
                    <Points claims={brief.competitors} sources={sources} />
                  </Part>
                ) : null}
                <Part title={fit ? `Why it's a ${fit[0].toLowerCase()}` : "Fit"}>
                  <Points claims={brief.verdict.why} sources={sources} />
                </Part>
                {brief.verdict.risks.length ? (
                  <Part title="Risks">
                    <Points claims={brief.verdict.risks} sources={sources} />
                  </Part>
                ) : null}
              </div>
            ) : (
              <Button size="sm" variant="ghost" className="self-start" onClick={() => setMore(true)}>
                Full research: why now, signals, Beacon angle, how to approach them, what we've tried and the fit
              </Button>
            )}
            {view.sources.length ? (
              <div className="border-t border-line-subtle pt-3">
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
          </>
        ) : legacy ? (
          <LegacyBody r={legacy} />
        ) : null}
      </CardBody>
    </Card>
  );
}

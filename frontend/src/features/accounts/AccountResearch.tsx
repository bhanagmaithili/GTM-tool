import { BrainCircuit, Copy, ListPlus, RefreshCw } from "lucide-react";
import { useState, type ReactNode } from "react";

import { snoozeTo } from "@/features/tasks/taskDue";
import { useRefreshTasks } from "@/features/tasks/useTaskActions";
import { useGetAccountResearch } from "@/shared/api/generated/accounts/accounts";
import type { AccountResearch as Research } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { createTask } from "@/shared/api/legacyWork";
import { formatRelative } from "@/shared/lib/format";
import { usePreference } from "@/shared/session/preferences";
import { Button, Card, CardBody, CardHeader, Tag, Tooltip, toast } from "@/shared/ui";
import { verdictColor } from "./labels";

function Part({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1">
      <h3 className="flex items-center justify-between gap-2 text-xs font-medium text-fg-muted">
        {title}
        {action}
      </h3>
      {children}
    </section>
  );
}

const outOfTen = (score: number | null) => (score === null ? "" : ` · ${Math.round(score)}/10`);

/** How long their implementations take, who they compete with, and why the research scored them: the pitch's raw material. */
function Background({ r }: { r: Research }) {
  const cycle = r.implementation;
  const spans = cycle
    ? (
        [
          ["Enterprise", cycle.enterprise],
          ["Mid-market", cycle.midmarket],
          ["Fastest", cycle.minimum],
        ] as const
      ).filter(([, value]) => value)
    : [];
  return (
    <div className="flex flex-col gap-4 border-t border-line-subtle pt-3">
      {cycle ? (
        <Part title="Their implementation cycle">
          {spans.length ? (
            <dl className="grid gap-2 sm:grid-cols-3">
              {spans.map(([label, value]) => (
                <div key={label} className="rounded-md bg-surface-raised px-2.5 py-1.5">
                  <dt className="text-xs text-fg-muted">{label}</dt>
                  <dd className="text-sm text-fg">{value}</dd>
                </div>
              ))}
            </dl>
          ) : null}
          {cycle.drivers.length ? (
            <div className="flex flex-wrap items-center gap-1.5 text-sm">
              <span className="text-fg-muted">Slowed by</span>
              {cycle.drivers.map((driver) => (
                <Tag key={driver}>{driver}</Tag>
              ))}
            </div>
          ) : null}
          {cycle.reviews ? <p className="text-sm text-fg">Reviews say: {cycle.reviews}</p> : null}
        </Part>
      ) : null}
      {r.competitors.length ? (
        <Part title="They compete with">
          <div className="flex flex-wrap gap-1.5">
            {r.competitors.map((name) => (
              <Tag key={name}>{name}</Tag>
            ))}
          </div>
        </Part>
      ) : null}
      {r.fit_why ? (
        <Part title={`Why it fits${outOfTen(r.fit_score)}`}>
          <p className="text-sm text-fg">{r.fit_why}</p>
        </Part>
      ) : null}
      {r.intent_why ? (
        <Part title={`Why now${outOfTen(r.intent_score)}`}>
          <p className="text-sm text-fg">{r.intent_why}</p>
        </Part>
      ) : null}
      {r.overview || r.core_focus ? (
        <Part title={r.category ? `What they do · ${r.category}` : "What they do"}>
          {r.overview ? <p className="text-sm text-fg">{r.overview}</p> : null}
          {r.core_focus ? <p className="text-sm text-fg-muted">Core focus: {r.core_focus}</p> : null}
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

/** The AI research's playbook: an opener, how to approach them, next steps to act on, and the background behind it. */
export function AccountResearch({ account, canAct, onResearch, researching }: Props) {
  const research = useGetAccountResearch(account.id);
  const refreshTasks = useRefreshTasks();
  const [morningHour] = usePreference("tasks.morning_hour", 9);
  const [more, setMore] = useState(false);
  const [tasked, setTasked] = useState<Set<string>>(new Set());
  const r = research.data;
  if (!r) return null;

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
  const background = Boolean(r.implementation || r.competitors.length || r.fit_why || r.intent_why || r.overview);

  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="inline-flex items-center gap-2">
              <BrainCircuit aria-hidden className="size-4 text-fg-muted" /> From the AI research
            </span>
            {r.classification ? <Tag color={verdictColor(r.classification.toLowerCase())}>{r.classification}</Tag> : null}
            <span className="text-xs font-normal text-fg-subtle">
              {[r.confidence ? `${r.confidence} confidence` : "", r.analyzed_at ? formatRelative(r.analyzed_at) : ""].filter(Boolean).join(" · ")}
            </span>
          </span>
        }
        actions={
          onResearch ? (
            <Tooltip content="Web search and Claude; no Apollo or Hunter credits">
              <Button size="sm" variant="ghost" loading={researching} onClick={onResearch}>
                <RefreshCw /> Research again
              </Button>
            </Tooltip>
          ) : null
        }
      />
      <CardBody className="flex flex-col gap-3">
        {r.opener ? (
          <Part
            title="Opener"
            action={
              <button
                type="button"
                aria-label="Copy the opener"
                className="rounded p-0.5 hover:text-fg"
                onClick={() => void navigator.clipboard.writeText(r.opener ?? "").then(() => toast.success("Opener copied"))}
              >
                <Copy className="size-3.5" />
              </button>
            }
          >
            <p className="rounded-md border-l-2 border-accent bg-surface-raised px-3 py-2 text-sm text-fg">{r.opener}</p>
          </Part>
        ) : null}
        {r.approach ? (
          <Part title="How to approach them">
            <p className="text-sm text-fg">{r.approach}</p>
          </Part>
        ) : null}
        {r.next_steps.length ? (
          <Part title="Next steps">
            <ul className="flex flex-col gap-1">
              {r.next_steps.map((step) => (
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
          </Part>
        ) : null}
        {background ? (
          more ? (
            <Background r={r} />
          ) : (
            <Button size="sm" variant="ghost" className="self-start" onClick={() => setMore(true)}>
              Implementation cycle, competitors and why it fits
            </Button>
          )
        ) : null}
      </CardBody>
    </Card>
  );
}

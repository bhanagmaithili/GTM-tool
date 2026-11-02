import { ArrowRight, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";

import { Markdown } from "@/features/zippy/Markdown";
import type { DealCycleView, MeetingDetail } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader, ErrorState, Skeleton } from "@/shared/ui";
import { safeUrl } from "./research";

/** Whatever shape the agent sent a field in, as a line a rep can read. */
function say(value: unknown): string {
  if (Array.isArray(value)) return value.map(say).filter(Boolean).join("; ");
  if (value && typeof value === "object") return Object.values(value).map(say).filter(Boolean).join(", ");
  return value === null || value === undefined ? "" : String(value);
}

/** Stored JSON sorts its keys, so a question and its answer are put back in that order. */
function answerLine(item: Record<string, unknown>): string {
  // Studio sends {question, choice, text}: the words they picked, with its letter only when there are no words.
  const answer = item.answer || item.text || item.choice;
  return answer ? [item.question, answer].map(say).filter(Boolean).join(" ") : say(item);
}

function Person({ person }: { person: Record<string, unknown> }) {
  const who = [person.name, person.title].filter((part) => typeof part === "string" && part).join(", ");
  const profile = safeUrl(person.linkedin_url ?? person.linkedin);
  // Studio sends why they matter as `note`.
  const why = person.note ?? person.why;
  return (
    <li className="break-words">
      {profile ? (
        <a href={profile} target="_blank" rel="noreferrer" className="font-medium text-fg hover:underline">
          {who}
        </a>
      ) : (
        <span className="font-medium text-fg">{who}</span>
      )}
      {why ? <span className="text-fg-muted">: {say(why)}</span> : null}
      {person.buying_role ? <span className="block text-xs text-fg-subtle">{say(person.buying_role)}</span> : null}
    </li>
  );
}

function Written({ view, current, due }: { view: DealCycleView; current: boolean; due: boolean }) {
  const answers = (view.answers ?? []).map(answerLine).filter(Boolean);
  const prep = Object.entries(view.prep ?? {}).filter(([, value]) => say(value));
  return (
    <CardBody className="flex flex-col gap-3 text-sm">
      {!current ? <p className="text-xs text-warning">{due ? "Written before this meeting was booked. A newer one comes when the Deal Assistant next runs." : "Written for an earlier meeting on this deal."}</p> : null}
      {view.highlights ? <p className="whitespace-pre-wrap break-words rounded-md bg-surface-raised px-3 py-2 text-fg">{view.highlights}</p> : null}
      {view.attendees?.length ? (
        <section className="flex flex-col gap-1">
          <h4 className="text-xs font-medium text-fg-muted">Who's joining</h4>
          <ul className="flex flex-col gap-1">
            {view.attendees.map((person, index) => (
              <Person key={index} person={person} />
            ))}
          </ul>
        </section>
      ) : null}
      {answers.length ? (
        <section className="flex flex-col gap-1">
          <h4 className="text-xs font-medium text-fg-muted">What they answered before the meeting</h4>
          <ul className="list-disc pl-4 text-fg marker:text-fg-subtle">
            {answers.map((answer, index) => (
              <li key={index} className="break-words">
                {answer}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {view.brief ? (
        <details open={!view.highlights}>
          <summary className="cursor-pointer font-medium text-fg">The full brief</summary>
          <div className="mt-2">
            <Markdown text={view.brief} />
          </div>
        </details>
      ) : null}
      {prep.length ? (
        <details>
          <summary className="cursor-pointer font-medium text-fg">Next-meeting prep</summary>
          <dl className="mt-2 flex flex-col gap-1 text-fg-muted">
            {prep.map(([key, value]) => (
              <div key={key} className="break-words">
                <dt className="inline font-medium text-fg capitalize">{key.replace(/_/g, " ")}: </dt>
                <dd className="inline">{say(value)}</dd>
              </div>
            ))}
          </dl>
        </details>
      ) : null}
    </CardBody>
  );
}

interface Props {
  meeting: MeetingDetail;
  view: DealCycleView | undefined;
  loading: boolean;
  failed: boolean;
  canEdit: boolean;
  onLink: () => void;
}

/** The Deal Assistant's brief, what a rep walks in with (spec 33.2). It's the deal's, so it's shown with when it was written. */
export function AgentBrief({ meeting: m, view, loading, failed, canEdit, onLink }: Props) {
  if (m.deal && loading) return <Skeleton className="h-32" />;
  const written = Boolean(view?.brief || view?.highlights);
  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex flex-wrap items-center gap-x-2">
            <span className="inline-flex items-center gap-2">
              <Sparkles aria-hidden className="size-4 text-fg-muted" /> Brief from the Deal Assistant
            </span>
            {view?.brief_at ? <span className="text-xs font-normal text-fg-subtle">Updated {formatRelative(view.brief_at)}</span> : null}
          </span>
        }
        actions={
          m.deal ? (
            <Link to={`/deals/${m.deal.id}?tab=cycle`} className="inline-flex items-center gap-1 text-xs text-accent hover:underline">
              Deal cycle <ArrowRight className="size-3" />
            </Link>
          ) : null
        }
      />
      {written && view ? (
        <Written view={view} current={m.prep.agent_brief} due={m.prep.brief_due} />
      ) : (
        <CardBody className="text-sm text-fg-muted">
          {!m.deal ? (
            <div className="flex flex-wrap items-center gap-2">
              <p className="min-w-0 flex-1 basis-60">It writes one for a meeting on a deal, and this meeting isn't on one yet.</p>
              {canEdit ? (
                <Button size="sm" onClick={onLink}>
                  Link the deal
                </Button>
              ) : null}
            </div>
          ) : failed ? (
            <ErrorState title="The brief didn't load" />
          ) : view?.refreshing ? (
            <p>The Deal Assistant is working on this deal now. The brief shows here when it's back.</p>
          ) : m.prep.brief_due ? (
            <p>No brief has come back yet. The Deal Assistant writes one when a meeting is booked, and again the evening before.</p>
          ) : (
            <p>The Deal Assistant doesn't write a brief for this meeting. It covers meetings booked on the calendar for open deals, not customers' meetings or repeats of a series.</p>
          )}
        </CardBody>
      )}
    </Card>
  );
}

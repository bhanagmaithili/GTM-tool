import { ExternalLink, Mic } from "lucide-react";
import { Fragment, useState } from "react";
import { Link } from "react-router-dom";

import { Markdown } from "@/features/zippy/Markdown";
import type { MeetingAttendee, PicklistOption, RecordMeeting, Speaker } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";
import { Tag, Tooltip } from "@/shared/ui";
import { OutcomeTag } from "./MeetingBits";

// Our side and theirs in the engagement panel's series slots.
const US = "var(--color-series-1)";
const THEM = "var(--color-series-2)";

const percent = (share: number) => `${Math.round(share * 100)}%`;

function Dot({ color }: { color: string }) {
  return (
    <svg aria-hidden viewBox="0 0 8 8" className="size-2 shrink-0">
      <circle cx="4" cy="4" r="4" fill={color} />
    </svg>
  );
}

/** Who did the talking, from the transcript's timings: our side against theirs, then each speaker. */
export function TalkSplit({ speakers }: { speakers: Speaker[] }) {
  if (!speakers.length) return null;
  const share = (internal: boolean) => speakers.filter((s) => s.internal === internal).reduce((total, s) => total + s.share, 0);
  const us = share(true);
  const them = share(false);
  return (
    <div className="flex flex-col gap-1.5">
      {/* A 100-unit bar: our share, a hairline gap, theirs; anyone the names didn't match stays the track's colour. */}
      <svg aria-hidden viewBox="0 0 100 4" preserveAspectRatio="none" className="h-1.5 w-full">
        <rect width="100" height="4" className="fill-surface-raised" />
        {us > 0 ? <rect width={Math.max(us * 100 - 0.5, 0.5)} height="4" fill={US} /> : null}
        {them > 0 ? <rect x={us * 100 + (us > 0 ? 0.5 : 0)} width={Math.max(them * 100 - 0.5, 0.5)} height="4" fill={THEM} /> : null}
      </svg>
      <p className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-fg-muted">
        <span className="inline-flex items-center gap-1">
          <Dot color={US} /> Us {percent(us)}
        </span>
        <span className="inline-flex items-center gap-1">
          <Dot color={THEM} /> Them {percent(them)}
        </span>
        <span className="text-fg-subtle">{speakers.slice(0, 5).map((s) => `${s.name} ${percent(s.share)}`).join(" · ")}</span>
      </p>
    </div>
  );
}

function name(person: MeetingAttendee): string {
  return person.name ?? person.email ?? "Someone";
}

/** Their people first (linked when we have them as prospects), then ours. */
function People({ attendees }: { attendees: MeetingAttendee[] }) {
  const theirs = attendees.filter((a) => !a.internal);
  const ours = attendees.filter((a) => a.internal);
  if (!attendees.length) return null;
  return (
    <p className="text-sm">
      <span className="text-fg-muted">Them: </span>
      {theirs.length
        ? theirs.map((person, index) => (
            <Fragment key={person.email ?? person.name ?? index}>
              {index ? ", " : ""}
              {person.prospect_id ? (
                <Link to={`/prospects/${person.prospect_id}`} className="text-fg hover:underline">
                  {name(person)}
                </Link>
              ) : (
                <Tooltip content="Not a prospect in the CRM yet">
                  <span className="text-fg">{name(person)}</span>
                </Tooltip>
              )}
              {person.title ? <span className="text-fg-muted"> ({person.title})</span> : null}
            </Fragment>
          ))
        : "nobody named"}
      {ours.length ? <span className="text-fg-muted"> · Us: {ours.map(name).join(", ")}</span> : null}
    </p>
  );
}

interface Props {
  meeting: RecordMeeting;
  types: PicklistOption[] | undefined;
  outcomes: PicklistOption[] | undefined;
  /** The page it's on: a deal's meetings don't repeat the deal. */
  scope: "account" | "deal" | "prospect";
}

/** One call that happened: when and what, the result, who was there and who spoke, what was said and what's next. */
export function PastMeetingCard({ meeting: m, types, outcomes, scope }: Props) {
  const [notes, setNotes] = useState(false);
  const notLogged = m.status === "scheduled";
  const context = scope === "prospect" ? m.account?.name : scope === "account" ? m.deal?.name : null;
  return (
    <li className="flex flex-col gap-2.5 rounded-lg border border-line px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Link to={`/meetings/${m.id}`} className="min-w-0 font-medium text-fg hover:underline">
          {m.title}
        </Link>
        {m.type ? <Tag>{labelOf(types, m.type) ?? m.type}</Tag> : null}
        {notLogged ? (
          <Tooltip content="Nobody logged how it went; log it on the meeting page">
            <span>
              <Tag>Result not logged</Tag>
            </span>
          </Tooltip>
        ) : (
          <OutcomeTag status={m.status} outcomes={outcomes} />
        )}
        {m.recording_id ? (
          <Tag color="purple">
            <Mic aria-hidden className="mr-1 inline size-3 align-[-2px]" />
            Recorded
          </Tag>
        ) : null}
        <span className="ml-auto text-xs whitespace-nowrap text-fg-subtle">
          {formatDateTime(m.scheduled_at)}
          {m.duration_minutes ? ` · ${m.duration_minutes} min` : ""}
        </span>
      </div>
      {context ? <p className="-mt-1.5 text-xs text-fg-muted">{context}</p> : null}
      <People attendees={m.attendees} />
      <TalkSplit speakers={m.speakers} />
      {m.summary ? <p className="text-sm text-fg">{m.summary}</p> : null}
      {m.next_steps.length ? (
        <div className="text-sm">
          <p className="text-xs font-medium text-fg-muted">Next steps</p>
          <ul className="ml-4 list-disc space-y-0.5 text-fg marker:text-fg-subtle">
            {m.next_steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {!m.recording_id && !m.summary ? <p className="text-sm text-fg-subtle">Not recorded by tl;dv.</p> : null}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        {m.notes ? (
          <button type="button" className="font-medium text-accent hover:underline" aria-expanded={notes} onClick={() => setNotes(!notes)}>
            {notes ? "Hide tl;dv's notes" : "tl;dv's notes"}
          </button>
        ) : null}
        <Link to={`/meetings/${m.id}`} className="font-medium text-accent hover:underline">
          {m.recording_id ? "Transcript and recording" : notLogged ? "Log the result" : "Open the meeting"}
        </Link>
        {m.recording_page ? (
          <a href={m.recording_page} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
            Open in tl;dv <ExternalLink aria-hidden className="size-3" />
          </a>
        ) : null}
      </div>
      {notes && m.notes ? (
        <div className="rounded-md bg-surface-raised px-3 py-2">
          <Markdown text={m.notes} />
        </div>
      ) : null}
    </li>
  );
}

import { Link2, Mic } from "lucide-react";
import { Link } from "react-router-dom";

import type { MeetingListItem, MeetingOptions } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { Button, Tag, Tooltip } from "@/shared/ui";
import { HiddenTag, IgnoreMeeting, StopIgnoring } from "./IgnoreMeeting";
import { AttendeeAvatars, JoinButton, OutcomeTag, PrepTag, SeniorityTag } from "./MeetingBits";
import { canIgnore, needsAccount } from "./meetingHidden";
import { countdown, phaseOf, timeOf, zoneName } from "./meetingTime";
import { OutcomeQuick } from "./OutcomeQuick";
import type { MeetingActions } from "./useMeetingActions";
import type { View } from "./useMeetingListState";

interface Props {
  meeting: MeetingListItem;
  view: View;
  now: Date;
  options: MeetingOptions | undefined;
  stageLabel: (stage: string | null) => string | null;
  actions: MeetingActions;
  canAct: boolean;
  from: string;
  /** The time zone the times are read in. */
  zone?: string;
}

/** When, what, with whom, and the one action that matters right now: join, log what happened, or nothing. */
export function MeetingRow({ meeting: m, view, now, options, stageLabel, actions, canAct, from, zone }: Props) {
  const phase = phaseOf(m.scheduled_at, now);
  const open = m.status === "scheduled";
  const late = open && phase === "ended";
  return (
    <li className="group/row flex items-start gap-3 px-3 py-2.5 hover:bg-surface-raised">
      <div className="w-[5.5rem] shrink-0 pt-0.5 text-right">
        <div className="text-sm font-semibold text-fg tabular-nums">{m.scheduled_at ? timeOf(m.scheduled_at, zone) : "—"}</div>
        {m.scheduled_at ? <div className="text-xs text-fg-subtle">{zoneName(m.scheduled_at, zone)}</div> : null}
        <div className={cn("text-xs tabular-nums", phase === "live" ? "font-medium text-success" : phase === "soon" ? "font-medium text-warning" : "text-fg-subtle")}>
          {view === "past" ? null : countdown(m.scheduled_at, now)}
        </div>
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <Link to={`/meetings/${m.id}`} state={{ from }} className="min-w-0 font-medium text-fg hover:underline">
            {m.title}
          </Link>
          {m.type ? <Tag color={colorOf(options?.types, m.type)}>{labelOf(options?.types, m.type) ?? m.type}</Tag> : null}
          {m.call_level ? (
            <Tooltip content={options?.call_levels.find((level) => level.value === m.call_level)?.hint?.split("\n")[0] ?? "Call level"}>
              <span>
                <Tag color={colorOf(options?.call_levels, m.call_level)}>{m.call_level}</Tag>
              </span>
            </Tooltip>
          ) : null}
          {m.internal ? <Tag>Internal</Tag> : null}
          {m.hidden ? <HiddenTag hidden={m.hidden} /> : null}
          {m.has_recording ? (
            <Tooltip content="Recorded on tl;dv">
              <Mic aria-label="Recorded" className="size-3.5 text-fg-subtle" />
            </Tooltip>
          ) : null}
        </div>
        <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-xs text-fg-muted">
          {m.account ? (
            <Link to={`/accounts/${m.account.id}`} className="hover:text-fg hover:underline">
              {m.account.name}
            </Link>
          ) : (
            <span className="text-fg-subtle">No account</span>
          )}
          {m.deal ? (
            <>
              <span aria-hidden>·</span>
              <Link to={`/deals/${m.deal.id}`} className="hover:text-fg hover:underline">
                {stageLabel(m.deal.stage) ?? "Deal"}
              </Link>
            </>
          ) : null}
          {m.rep ? (
            <>
              <span aria-hidden>·</span>
              <span>{m.rep.name}</span>
            </>
          ) : null}
          {m.sdr && m.sdr.id !== m.rep?.id ? (
            <>
              <span aria-hidden>·</span>
              <span>SDR {m.sdr.name}</span>
            </>
          ) : null}
        </div>
        {m.external_count ? (
          <div className="mt-1 flex items-center gap-2">
            <AttendeeAvatars people={m.attendees_preview} total={m.external_count} />
            <SeniorityTag seniority={m.top_seniority} />
          </div>
        ) : null}
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1.5 sm:flex-row sm:items-center">
        {m.hidden ? (
          <>
            {open && !late ? <JoinButton meeting={m} now={now} /> : null}
            {canAct && m.hidden.kind === "ignored" ? <StopIgnoring meetingId={m.id} /> : null}
            {canAct && needsAccount(m.hidden) ? (
              <Button asChild size="sm">
                <Link to={`/meetings/${m.id}?link=1`} state={{ from }}>
                  <Link2 /> Link account
                </Link>
              </Button>
            ) : null}
          </>
        ) : view === "past" || !open ? (
          <OutcomeTag status={m.status} outcomes={options?.outcomes} />
        ) : late || view === "needs_outcome" ? (
          <OutcomeQuick meetingId={m.id} status={m.status} outcomes={options?.outcomes} actions={actions} disabled={!canAct} />
        ) : (
          <>
            <PrepTag meeting={m} id={m.id} from={from} />
            <JoinButton meeting={m} now={now} />
          </>
        )}
        {canAct && canIgnore(m.hidden) ? <IgnoreMeeting meetingId={m.id} /> : null}
      </div>
    </li>
  );
}

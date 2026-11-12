import { ArrowLeft, ChevronRight, ClipboardCheck, Copy, Link2, MoreHorizontal, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";

import type { MeetingDetail, MeetingOptions } from "@/shared/api/generated/model";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { Button, InlineEdit, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, Tag, toast } from "@/shared/ui";
import { HiddenTag, IgnoreMeeting, StopIgnoring } from "./IgnoreMeeting";
import { JoinButton, OutcomeTag, SeniorityTag } from "./MeetingBits";
import { canIgnore } from "./meetingHidden";
import { countdown, dayLabel, phaseOf, timeOf, zoneName } from "./meetingTime";
import { useMeetingZone } from "./useMeetingZone";
import { MeetingZippyMenu } from "./MeetingZippyMenu";
import type { MeetingActions } from "./useMeetingActions";

const SOURCE_TAGS: Record<string, string> = { google_calendar: "Google Calendar", tldv: "tl;dv", fireflies: "Fireflies", manual: "Added by hand" };

interface Props {
  meeting: MeetingDetail;
  options: MeetingOptions | undefined;
  actions: MeetingActions;
  canEdit: boolean;
  now: Date;
  back: { to: string; label: string };
  stageLabel: string | null;
  onOutcome: () => void;
  onLink: () => void;
  onDelete: () => void;
}

/** When it is, who it's with, where it stands, and the move that fits the moment. */
// Why Beacon marked a meeting when no one logged it (gtm.modules.meetings.autoheld).
const HELD_FROM: Record<string, string> = {
  recording: "Marked held: someone from their side spoke on the recording",
  notes: "Marked held: the notes show them on the call",
  no_client: "Marked no-show: only our people spoke on the recording",
  stage_move: "Marked held: the deal moved on after it",
  email: "Marked held: we emailed them after it",
};

export function MeetingHeader({ meeting: m, options, actions, canEdit, now, back, stageLabel, onOutcome, onLink, onDelete }: Props) {
  const { zone } = useMeetingZone();
  const phase = phaseOf(m.scheduled_at, now);
  const started = phase === "live" || phase === "ended";
  return (
    <header className="border-b border-line px-4 pt-3 pb-4 md:px-6">
      <nav aria-label="Breadcrumb" className="mb-3 flex min-w-0 items-center gap-1 text-sm text-fg-muted">
        <Link to={back.to} className="inline-flex min-w-0 items-center gap-1 rounded hover:text-fg">
          <ArrowLeft className="size-3.5 shrink-0" /> <span className="truncate">{back.label}</span>
        </Link>
        <ChevronRight aria-hidden className="size-3.5 shrink-0 text-fg-subtle" />
        <span className="truncate text-fg">{m.title}</span>
      </nav>
      <div className="flex flex-wrap items-start gap-x-4 gap-y-3">
        <div className="min-w-0 flex-1 basis-72">
          <div className="text-xl font-semibold tracking-tight text-fg">
            {canEdit && m.source !== "google_calendar" ? (
              <InlineEdit label="Meeting title" value={m.title} className="text-xl" onSave={(value) => (value ? actions.save(m.id, { title: value }, "Title saved") : Promise.reject(new Error("A meeting needs a title")))} />
            ) : (
              m.title
            )}
          </div>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-sm text-fg-muted">
            <span className="font-medium text-fg">{m.scheduled_at ? `${dayLabel(m.scheduled_at, now, zone)}, ${timeOf(m.scheduled_at, zone)} ${zoneName(m.scheduled_at, zone)}` : "No date set"}</span>
            {m.scheduled_at && m.status === "scheduled" ? <span className={phase === "live" ? "text-success" : undefined}>({countdown(m.scheduled_at, now)})</span> : null}
            <span aria-hidden>·</span>
            {m.account ? (
              <Link to={`/accounts/${m.account.id}`} className="text-fg hover:underline">
                {m.account.name}
              </Link>
            ) : (
              <span className="text-warning">No account linked</span>
            )}
            {m.deal ? (
              <>
                <span aria-hidden>·</span>
                <Link to={`/deals/${m.deal.id}`} className="hover:text-fg hover:underline">
                  {m.deal.name}
                  {stageLabel ? ` (${stageLabel})` : ""}
                </Link>
              </>
            ) : null}
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
            {m.hidden ? <HiddenTag hidden={m.hidden} /> : null}
            {m.status === "scheduled" ? <Tag color={started && !m.hidden ? "amber" : "blue"}>{started && !m.hidden ? "Outcome not logged" : "Scheduled"}</Tag> : <OutcomeTag status={m.status} outcomes={options?.outcomes} />}
            {m.held_from ? (
              <span className="text-xs text-fg-muted" title="Beacon marked this. Log a different outcome if that's wrong.">
                {HELD_FROM[m.held_from]}
              </span>
            ) : null}
            {m.type ? <Tag color={colorOf(options?.types, m.type)}>{labelOf(options?.types, m.type) ?? m.type}</Tag> : null}
            {m.call_level ? <Tag color={colorOf(options?.call_levels, m.call_level)}>{m.call_level}</Tag> : null}
            <SeniorityTag seniority={m.top_seniority} />
            {m.internal ? <Tag>Internal</Tag> : null}
            {m.source ? <Tag>{SOURCE_TAGS[m.source] ?? m.source}</Tag> : null}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canEdit ? <MeetingZippyMenu meeting={m} options={options} /> : null}
          {canEdit && m.needs_review ? (
            <Button size="sm" onClick={onLink}>
              <Link2 /> Link account and deal
            </Button>
          ) : null}
          {canEdit && started && m.status === "scheduled" && !m.hidden ? (
            <Button size="sm" variant="primary" onClick={onOutcome}>
              <ClipboardCheck /> Log what happened
            </Button>
          ) : null}
          <JoinButton meeting={m} now={now} />
          {canEdit && canIgnore(m.hidden) ? <IgnoreMeeting meetingId={m.id} /> : null}
          {canEdit && m.hidden?.kind === "ignored" ? <StopIgnoring meetingId={m.id} /> : null}
          <Menu>
            <MenuTrigger asChild>
              <Button size="icon" variant="secondary" aria-label="More actions">
                <MoreHorizontal />
              </Button>
            </MenuTrigger>
            <MenuContent align="end">
              <MenuItem onSelect={() => void navigator.clipboard.writeText(window.location.href.split("?")[0]).then(() => toast.success("Link copied"))}>
                <Copy /> Copy link
              </MenuItem>
              {canEdit ? (
                <MenuItem onSelect={onLink}>
                  <Link2 /> Link account and deal
                </MenuItem>
              ) : null}
              {canEdit ? (
                <>
                  <MenuSeparator />
                  <MenuItem onSelect={onDelete} className="text-danger">
                    <Trash2 /> Delete meeting
                  </MenuItem>
                </>
              ) : null}
            </MenuContent>
          </Menu>
        </div>
      </div>
    </header>
  );
}

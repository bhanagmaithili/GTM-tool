import { CircleAlert, FileCheck2, Video } from "lucide-react";
import { Link } from "react-router-dom";

import type { MeetingAttendee, MeetingListItem, PicklistOption } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { Avatar, Button, Tag, Tooltip } from "@/shared/ui";
import { phaseOf } from "./meetingTime";

/** Join opens ten minutes early; until then the link is there but quiet. */
export function JoinButton({ meeting, now, className }: { meeting: Pick<MeetingListItem, "join_url" | "scheduled_at" | "status">; now: Date; className?: string }) {
  const phase = phaseOf(meeting.scheduled_at, now);
  if (!meeting.join_url || meeting.status !== "scheduled" || phase === "ended") return null;
  const urgent = phase === "soon" || phase === "live";
  return (
    <Button asChild size="sm" variant={urgent ? "primary" : "secondary"} className={className}>
      <a href={meeting.join_url} target="_blank" rel="noreferrer">
        <Video /> Join
      </a>
    </Button>
  );
}

const SENIORITY = {
  exec: { label: "Exec in the room", color: "purple" as const },
  vp: { label: "VP or Head", color: "blue" as const },
  director: { label: "Director", color: "gray" as const },
};

/** The most senior person from their side: a demo held with a VP, Head or C-level is a Direct SQL. */
export function SeniorityTag({ seniority }: { seniority: MeetingListItem["top_seniority"] }) {
  if (!seniority) return null;
  const meta = SENIORITY[seniority];
  return (
    <Tooltip content={seniority === "director" ? "Director or AVP: moving the deal to Qualified after this meeting counts as an SQL" : "Held with a VP, Head or C-level, this demo counts as a Direct SQL"}>
      <span>
        <Tag color={meta.color}>{meta.label}</Tag>
      </span>
    </Tooltip>
  );
}

/** The prep tag. With a brief or prep ready and somewhere to open it (`id`), it is the way in: the meeting's Prep tab. */
export function PrepTag({ meeting, id, from }: { meeting: Pick<MeetingListItem, "prep" | "needs_review" | "internal" | "account" | "deal">; id?: string; from?: string }) {
  if (meeting.internal) return null;
  if (meeting.needs_review) {
    return (
      <Tooltip content="Link the account and deal so the brief and the credit land in the right place">
        <span>
          <Tag color="amber">
            <CircleAlert className="size-3" /> {meeting.account ? "No deal" : "No account"}
          </Tag>
        </span>
      </Tooltip>
    );
  }
  const ready = meeting.prep.agent_brief || meeting.prep.researched;
  const tag = (
    <Tag color="green">
      <FileCheck2 className="size-3" /> {meeting.prep.agent_brief ? "Brief ready" : "Prep ready"}
    </Tag>
  );
  return ready ? (
    id ? (
      <Link to={`/meetings/${id}?tab=prep`} state={{ from }} data-tour="meeting-brief-tag" aria-label={`Open the ${meeting.prep.agent_brief ? "brief" : "prep"}`} className="rounded-md hover:opacity-80 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        {tag}
      </Link>
    ) : (
      tag
    )
  ) : meeting.prep.brief_due ? (
    <Tag>No brief yet</Tag>
  ) : null;
}

export function OutcomeTag({ status, outcomes }: { status: string; outcomes: PicklistOption[] | undefined }) {
  if (status === "scheduled") return <Tag>No outcome</Tag>;
  return (
    <Tag color={colorOf(outcomes, status)} dot>
      {labelOf(outcomes, status) ?? status}
    </Tag>
  );
}

/** Their side, as initials; hover for name and title. */
export function AttendeeAvatars({ people, total, className }: { people: MeetingAttendee[]; total: number; className?: string }) {
  if (!total) return null;
  return (
    <span className={cn("inline-flex items-center", className)}>
      {people.map((person, index) => (
        <Tooltip key={`${person.email ?? person.name}-${index}`} content={[person.name ?? person.email, person.title].filter(Boolean).join(" · ")}>
          <span className={cn("rounded-full ring-2 ring-surface", index > 0 && "-ml-1.5")}>
            <Avatar name={person.name ?? person.email} size="sm" />
          </span>
        </Tooltip>
      ))}
      {total > people.length ? <span className="ml-1 text-xs text-fg-muted tabular-nums">+{total - people.length}</span> : null}
    </span>
  );
}

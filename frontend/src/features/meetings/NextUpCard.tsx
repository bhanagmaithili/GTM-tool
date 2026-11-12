import { ArrowRight, CalendarClock } from "lucide-react";
import { Link } from "react-router-dom";

import type { MeetingListItem } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Button } from "@/shared/ui";
import { AttendeeAvatars, JoinButton, PrepTag, SeniorityTag } from "./MeetingBits";
import { countdown, dayLabel, phaseOf, timeOf, zoneName } from "./meetingTime";

/** Your next meeting, with the way in: the prep, and the join link once it's close. */
export function NextUpCard({ meeting: m, now, zone, from }: { meeting: MeetingListItem; now: Date; zone?: string; from?: string }) {
  const phase = phaseOf(m.scheduled_at, now);
  return (
    <section
      aria-label="Next up"
      className={cn("flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border px-4 py-3", phase === "live" || phase === "soon" ? "border-accent/50 bg-accent-soft" : "border-line bg-surface")}
    >
      <CalendarClock aria-hidden className="size-5 shrink-0 text-accent" />
      <div className="min-w-0 flex-1 basis-60">
        <div className="text-xs font-medium text-fg-muted">
          {phase === "live" ? "Happening now" : "Next up"} · {m.scheduled_at ? `${dayLabel(m.scheduled_at, now, zone)} ${timeOf(m.scheduled_at, zone)} ${zoneName(m.scheduled_at, zone)}, ${countdown(m.scheduled_at, now)}` : "No date set"}
        </div>
        <Link to={`/meetings/${m.id}`} className="block truncate font-semibold text-fg hover:underline">
          {m.title}
        </Link>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-fg-muted">
          {m.account ? <span>{m.account.name}</span> : null}
          <AttendeeAvatars people={m.attendees_preview} total={m.external_count} />
          <SeniorityTag seniority={m.top_seniority} />
          <PrepTag meeting={m} id={m.id} from={from} />
        </div>
      </div>
      <div className="flex items-center gap-2">
        <Button asChild size="sm">
          <Link to={`/meetings/${m.id}`}>
            Open prep <ArrowRight />
          </Link>
        </Button>
        <JoinButton meeting={m} now={now} />
      </div>
    </section>
  );
}

import { Link2, Video } from "lucide-react";
import { Link } from "react-router-dom";

import { IgnoreMeeting } from "@/features/meetings/IgnoreMeeting";
import { dayLabel, timeOf } from "@/features/meetings/meetingTime";
import type { Meeting } from "@/shared/api/generated/model";
import { Button } from "@/shared/ui";

const FROM_MY_DAY = { backTo: "/my-day", backLabel: "My day" };

/** Sounds like a sale, with no account: link it so it gets a brief and counts, or say it doesn't matter. */
export function MeetingsToLink({ meetings, now, canAct }: { meetings: Meeting[]; now: Date; canAct: boolean }) {
  return (
    <ul className="flex flex-col gap-2">
      {meetings.map((m) => (
        <li key={m.id} className="rounded-lg border border-line p-2.5 text-sm">
          <div className="text-xs text-fg-muted tabular-nums">
            {dayLabel(m.at, now)}, {timeOf(m.at)} · No account
          </div>
          <Link to={`/meetings/${m.id}`} state={FROM_MY_DAY} className="mt-0.5 block font-medium text-fg hover:underline">
            {m.title}
          </Link>
          <div className="mt-2 flex flex-wrap items-center gap-1.5 empty:hidden">
            {m.url && new Date(m.at) >= now ? (
              <Button asChild size="sm">
                <a href={m.url} target="_blank" rel="noreferrer">
                  <Video /> Join
                </a>
              </Button>
            ) : null}
            {canAct ? (
              <>
                <Button asChild size="sm" variant="primary">
                  <Link to={`/meetings/${m.id}?link=1`} state={FROM_MY_DAY}>
                    <Link2 /> Link account
                  </Link>
                </Button>
                <IgnoreMeeting meetingId={m.id} />
              </>
            ) : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

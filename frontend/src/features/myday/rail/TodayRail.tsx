import { Link } from "react-router-dom";

import { LIVE_MS, timeOf } from "@/features/meetings/meetingTime";
import { ZippyMark } from "@/features/zippy/ZippyMark";
import type { Meeting, MyMeeting } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { RailBlock } from "./RailBlock";

interface Props {
  meetings: Meeting[];
  briefs: MyMeeting[];
  upcomingWeek: number;
  tasksHref: string;
  now: Date;
  onOpen: (meeting: Meeting) => void;
}

/** Today's meetings as a timeline. A filled dot has started; the agent's mark says its brief is ready. */
export function TodayRail({ meetings, briefs, upcomingWeek, tasksHref, now, onOpen }: Props) {
  const ready = new Set(briefs.filter((row) => row.brief_ready).map((row) => row.meeting_id));
  const count = meetings.length;
  const summary = count ? `${count} ${count === 1 ? "meeting" : "meetings"}` : "No meetings";
  return (
    <RailBlock id="myday-today" label="Today" summary={summary} tour="myday-briefs">
      {count ? (
        <ul className="flex flex-col gap-1.5">
          {meetings.map((m) => {
            const started = new Date(m.at).getTime() <= now.getTime();
            const over = new Date(m.at).getTime() <= now.getTime() - LIVE_MS;
            return (
              <li key={m.id}>
                <button type="button" onClick={() => onOpen(m)} data-tour="myday-brief-link" className="flex w-full min-w-0 items-center gap-2 text-left text-sm hover:underline">
                  <span className="w-16 shrink-0 text-xs text-fg-muted tabular-nums">{timeOf(m.at)}</span>
                  <span aria-hidden className={cn("size-1.5 shrink-0 rounded-full border border-fg-subtle", started && "bg-fg-subtle")} />
                  <span className={cn("min-w-0 flex-1 truncate", over ? "text-fg-muted" : "text-fg")}>{m.title}</span>
                  {ready.has(m.id) || m.has_brief ? <ZippyMark className="size-3.5 shrink-0" /> : null}
                </button>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-sm text-fg-muted">No meetings today.</p>
      )}
      <div className="flex flex-wrap gap-x-3 text-xs text-fg-muted">
        <Link to="/meetings" className="hover:text-fg hover:underline">
          All meetings →
        </Link>
        {/* This number is tasks and follow-ups, not meetings, so it's named as what it is. */}
        {upcomingWeek ? (
          <Link to={tasksHref} className="hover:text-fg hover:underline">
            {upcomingWeek} more {upcomingWeek === 1 ? "task" : "tasks"} this week →
          </Link>
        ) : null}
      </div>
    </RailBlock>
  );
}

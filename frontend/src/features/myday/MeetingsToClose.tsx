import { Link } from "react-router-dom";

import { IgnoreMeeting } from "@/features/meetings/IgnoreMeeting";
import { dayLabel, timeOf } from "@/features/meetings/meetingTime";
import { OutcomeQuick } from "@/features/meetings/OutcomeQuick";
import { useMeetingActions } from "@/features/meetings/useMeetingActions";
import { useGetMeetingOptions } from "@/shared/api/generated/meetings/meetings";
import type { Meeting } from "@/shared/api/generated/model";

/** Meetings that ended with nothing logged: one click says it happened, so the reports and the credit are right. */
export function MeetingsToClose({ meetings, now, canAct }: { meetings: Meeting[]; now: Date; canAct: boolean }) {
  const { data: options } = useGetMeetingOptions({ query: { staleTime: 5 * 60_000 } });
  const actions = useMeetingActions();
  return (
    <ul className="flex flex-col gap-2">
      {meetings.map((m) => (
        <li key={m.id} className="rounded-lg border border-line p-2.5 text-sm">
          <div className="text-xs text-fg-muted tabular-nums">
            {dayLabel(m.at, now)}, {timeOf(m.at)}
            {m.account ? ` · ${m.account.name}` : ""}
          </div>
          <Link to={`/meetings/${m.id}?tab=outcome`} state={{ backTo: "/my-day", backLabel: "My day" }} className="mt-0.5 block font-medium text-fg hover:underline">
            {m.title}
          </Link>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <OutcomeQuick meetingId={m.id} status="scheduled" outcomes={options?.outcomes} actions={actions} disabled={!canAct} />
            {canAct ? <IgnoreMeeting meetingId={m.id} /> : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

import { Target } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { dayLabel, timeOf } from "@/features/meetings/meetingTime";
import { QualifyMeeting } from "@/features/plan/QualifyMeeting";
import type { FirstMeeting } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { Button, Tag, Tooltip } from "@/shared/ui";

interface Props {
  meetings: FirstMeeting[];
  now: Date;
  canAct: boolean;
  onMarked: () => void;
}

const FROM_MY_DAY = { backTo: "/my-day", backLabel: "My day" };

/** "2026-10-30" for the reader's own day, to compare with a meeting's due date. */
function localDay(now: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** First meetings you held that the sales plan waits on you to mark: qualified or not decides the SDR's points. */
export function FirstMeetingsToMark({ meetings, now, canAct, onMarked }: Props) {
  const [open, setOpen] = useState<string | null>(null);
  const today = localDay(now);
  return (
    <ul className="flex flex-col gap-2">
      {meetings.map((m) => {
        const late = m.due < today;
        return (
          <li key={m.meeting_id} className="rounded-lg border border-line p-2.5 text-sm">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <Link to={`/meetings/${m.meeting_id}?tab=outcome`} state={FROM_MY_DAY} className="font-medium text-fg hover:underline">
                  {m.account.name}
                </Link>
                <p className="truncate text-xs text-fg-muted">
                  {dayLabel(m.at, now)}, {timeOf(m.at)} · {m.title}
                  {m.sdr ? ` · SDR ${m.sdr.name}` : ""}
                </p>
              </div>
              <Tooltip content={`After ${formatDay(m.cutoff)} an unmarked meeting earns nothing.`}>
                <span>
                  <Tag color={late ? "red" : "amber"} dot>
                    {late ? `Was due ${formatDay(m.due)}` : `Mark by ${formatDay(m.due)}`}
                  </Tag>
                </span>
              </Tooltip>
            </div>
            {canAct && open === m.meeting_id ? (
              <div className="mt-2">
                <QualifyMeeting
                  meetingId={m.meeting_id}
                  onSaved={() => {
                    setOpen(null);
                    onMarked();
                  }}
                />
              </div>
            ) : canAct ? (
              <Button size="sm" className="mt-2" onClick={() => setOpen(m.meeting_id)}>
                <Target /> Mark it
              </Button>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

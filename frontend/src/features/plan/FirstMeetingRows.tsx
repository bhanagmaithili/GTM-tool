import { Link } from "react-router-dom";

import type { FirstMeeting } from "@/shared/api/generated/model";
import { formatDate, formatDay } from "@/shared/lib/format";
import { EmptyState, Tag, Tooltip } from "@/shared/ui";
import { STATUS } from "./planFormat";

interface Props {
  meetings: FirstMeeting[];
  /** Whose name to show beside each meeting. */
  who?: "sdr" | "ae";
  empty: string;
}

/** First meetings and where each stands for the plan: what it earns, and whose call it's waiting on. */
export function FirstMeetingRows({ meetings, who, empty }: Props) {
  if (!meetings.length) return <EmptyState title={empty} className="py-6" />;
  return (
    <ul className="flex flex-col divide-y divide-line-subtle">
      {meetings.map((m) => {
        const status = STATUS[m.status];
        const person = who === "sdr" ? m.sdr : who === "ae" ? m.ae : null;
        return (
          <li key={m.meeting_id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 text-sm">
            <div className="min-w-0 flex-1 basis-56">
              <Link to={`/meetings/${m.meeting_id}`} className="font-medium text-fg hover:underline">
                {m.account.name}
              </Link>
              <p className="truncate text-xs text-fg-muted">
                {formatDate(m.at)} · {m.title}
                {person ? ` · ${who === "sdr" ? "SDR" : "AE"} ${person.name}` : ""}
              </p>
            </div>
            {m.inbound ? (
              <Tooltip content="A marketing lead: it goes to the AE and earns the SDR nothing.">
                <span>
                  <Tag>Marketing lead</Tag>
                </span>
              </Tooltip>
            ) : null}
            {m.motion ? <Tag color="blue">{m.motion}</Tag> : null}
            <Tooltip content={m.status === "waiting" ? `The AE's deadline is ${formatDay(m.due)}; it earns nothing after ${formatDay(m.cutoff)}.` : status.hint}>
              <span>
                <Tag color={status.color} dot>
                  {status.label}
                </Tag>
              </span>
            </Tooltip>
            <span className="w-16 text-right text-fg-muted tabular-nums">
              {m.counted ? `${m.points} pt${m.points === 1 ? "" : "s"}` : m.status === "waiting" ? "pending" : "0 pts"}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

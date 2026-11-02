import { useState } from "react";
import { Link } from "react-router-dom";

import { EngagementPanel } from "@/features/engagement/EngagementPanel";
import { useGetProspectEngagement, useGetProspectMeetings } from "@/shared/api/generated/prospects/prospects";
import { formatDateTime } from "@/shared/lib/format";
import { ProspectActivity } from "./ProspectActivity";

/** What's coming up, how it's going, and everything that happened, newest first. */
export function ActivityTab({ prospectId, canComment, now, meetingsFirst = false }: { prospectId: string; canComment: boolean; now: Date; meetingsFirst?: boolean }) {
  const engagement = useGetProspectEngagement(prospectId);
  const meetings = useGetProspectMeetings(prospectId);
  const [chart, setChart] = useState(false);
  const e = engagement.data;
  const touches = (e?.rep_90d ?? 0) + (e?.client_90d ?? 0);
  const small = !e || e.state === "not_started" || touches < 3;
  return (
    <div className="flex flex-col gap-5">
      {meetings.data?.upcoming.length ? (
        <section>
          <h2 className="mb-1 text-xs font-medium tracking-wide text-fg-subtle uppercase">Coming up</h2>
          <ul className="flex flex-col gap-1 text-sm">
            {meetings.data.upcoming.map((meeting) => (
              <li key={meeting.id}>
                <span className="text-fg-muted">{meeting.scheduled_at ? formatDateTime(meeting.scheduled_at) : "No date yet"} · </span>
                <Link to={`/meetings/${meeting.id}`} className="font-medium text-fg hover:underline">
                  {meeting.title}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {small && !chart ? (
        e ? (
          <p className="flex flex-wrap items-center gap-x-2 text-sm text-fg-muted">
            <span className="font-medium text-fg">{e.label}</span>
            {e.reason ? <span>· {e.reason}</span> : null}
            <button type="button" onClick={() => setChart(true)} className="text-xs font-medium text-accent hover:underline">
              Show chart
            </button>
          </p>
        ) : null
      ) : (
        <EngagementPanel detail={e} loading={engagement.isLoading} scope="prospect" now={now} />
      )}
      <ProspectActivity prospectId={prospectId} canComment={canComment} initialKinds={meetingsFirst ? ["meeting"] : undefined} />
    </div>
  );
}

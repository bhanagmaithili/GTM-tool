import { useState } from "react";

import { EngagementPanel } from "@/features/engagement/EngagementPanel";
import { MeetingsView } from "@/features/meetings/RecordMeetings";
import { useGetProspectEngagement, useGetProspectMeetings } from "@/shared/api/generated/prospects/prospects";
import { ProspectActivity } from "./ProspectActivity";

/** Their meetings and what was said at each, how it's going, and everything that happened, newest first. */
export function ActivityTab({ prospectId, canComment, now, meetingsFirst = false }: { prospectId: string; canComment: boolean; now: Date; meetingsFirst?: boolean }) {
  const engagement = useGetProspectEngagement(prospectId);
  const meetings = useGetProspectMeetings(prospectId);
  const [chart, setChart] = useState(false);
  const e = engagement.data;
  const touches = (e?.rep_90d ?? 0) + (e?.client_90d ?? 0);
  const small = !e || e.state === "not_started" || touches < 3;
  return (
    <div className="flex flex-col gap-5">
      {meetings.data?.upcoming.length || meetings.data?.past.length ? <MeetingsView data={meetings.data} loading={false} failed={false} scope="prospect" now={now} /> : null}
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

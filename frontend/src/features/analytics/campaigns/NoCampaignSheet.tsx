import { Link } from "react-router-dom";

import { useGetAnalyticsNoCampaignMeetings } from "@/shared/api/generated/analytics/analytics";
import { formatDay } from "@/shared/lib/format";
import { Dialog, EmptyState, ErrorState, Skeleton } from "@/shared/ui";
import { scopeLabel, v2Params, type AnalyticsScope } from "../useAnalyticsScope";

/** The meetings booked in the period that no campaign reply led to: the list behind the No campaign row. */
export function NoCampaignSheet({ scope, onClose }: { scope: AnalyticsScope; onClose: () => void }) {
  const { data, isLoading, error } = useGetAnalyticsNoCampaignMeetings(v2Params(scope));
  return (
    <Dialog
      open
      side="right"
      className="w-[min(40rem,100vw)]"
      onOpenChange={(open) => !open && onClose()}
      title="Meetings no campaign reply led to"
      description={isLoading ? "Loading…" : `${scopeLabel(scope)} · ${data?.total ?? 0}`}
    >
      {isLoading ? (
        <Skeleton className="h-48" />
      ) : error ? (
        <ErrorState title="Couldn't load these meetings" />
      ) : !data?.meetings.length ? (
        <EmptyState title="Nothing here" description="Every meeting in this period followed a campaign reply." />
      ) : (
        <ul className="divide-y divide-line-subtle">
          {data.meetings.map((meeting) => (
            <li key={meeting.id} className="py-2.5 text-sm">
              <p className="font-medium text-fg">
                <Link to={`/meetings/${meeting.id}`} className="hover:underline">
                  {meeting.title || "Meeting"}
                </Link>
              </p>
              <p className="text-xs text-fg-muted">
                {[meeting.account, meeting.booked_at ? `booked ${formatDay(meeting.booked_at.slice(0, 10))}` : null, meeting.scheduled_at ? `for ${formatDay(meeting.scheduled_at.slice(0, 10))}` : null].filter(Boolean).join(" · ")}
              </p>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}

import { EngagementPanel } from "@/features/engagement/EngagementPanel";
import { MeetingsView } from "@/features/meetings/RecordMeetings";
import { useGetAccountEngagement, useGetAccountMeetings } from "@/shared/api/generated/accounts/accounts";
import { Timeline } from "@/features/timeline/Timeline";
import { getAccountTimeline, getGetAccountTimelineQueryKey } from "@/shared/api/generated/timeline/timeline";
import { AccountNoteBox } from "./AccountNoteBox";

/** How it's going, what's booked, a note, and everything that happened, filterable by kind. */
export function ActivityTab({ accountId, canEdit, meetingsOnly }: { accountId: string; canEdit: boolean; meetingsOnly?: boolean }) {
  const engagement = useGetAccountEngagement(accountId);
  const meetings = useGetAccountMeetings(accountId);
  const detail = engagement.data?.engagement;
  const upcoming = meetings.data?.upcoming ?? [];
  return (
    <div className="flex flex-col gap-5 py-5">
      {detail?.state === "not_started" ? (
        <p className="text-sm text-fg-muted">
          <span className="font-medium text-fg">{detail.label}</span> · {detail.reason}
        </p>
      ) : (
        <EngagementPanel detail={detail} loading={engagement.isLoading} scope="account" />
      )}
      {upcoming.length && meetings.data ? <MeetingsView data={{ ...meetings.data, past: [] }} loading={false} failed={false} scope="account" /> : null}
      {canEdit ? <AccountNoteBox accountId={accountId} /> : null}
      <Timeline
        queryKey={getGetAccountTimelineQueryKey(accountId)}
        fetchPage={(cursor, kinds, signal) => getAccountTimeline(accountId, { cursor, kind: kinds.length ? kinds : undefined }, { signal })}
        empty={{ title: "Nothing here yet", description: "Calls, emails, LinkedIn touches, meetings and notes on this account show up here." }}
        initialKinds={meetingsOnly ? ["meeting"] : undefined}
      />
    </div>
  );
}

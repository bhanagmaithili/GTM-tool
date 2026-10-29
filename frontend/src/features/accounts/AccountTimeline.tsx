import { Timeline } from "@/features/timeline/Timeline";
import { getAccountTimeline, getGetAccountTimelineQueryKey } from "@/shared/api/generated/timeline/timeline";

/** Calls, emails, LinkedIn touches, notes, stage changes and meetings across the account, newest first. */
export function AccountTimeline({ accountId }: { accountId: string }) {
  return (
    <Timeline
      queryKey={getGetAccountTimelineQueryKey(accountId)}
      fetchPage={(cursor, kind, signal) => getAccountTimeline(accountId, { ...(cursor ? { cursor } : {}), ...(kind.length ? { kind } : {}) }, { signal })}
      empty={{ title: "No activity yet", description: "Calls, emails, meetings and notes on this account show up here." }}
    />
  );
}

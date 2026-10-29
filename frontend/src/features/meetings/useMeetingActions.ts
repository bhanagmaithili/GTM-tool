import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { getListDealsQueryKey } from "@/shared/api/generated/deals/deals";
import { getGetMeetingQueryKey, getListMeetingsQueryKey } from "@/shared/api/generated/meetings/meetings";
import { getGetMyDayCountQueryKey, getGetMyDayQueryKey } from "@/shared/api/generated/my-day/my-day";
import { isApiError } from "@/shared/api/http";
import { updateMeeting, type MeetingChange } from "@/shared/api/legacyMeetings";
import { toast } from "@/shared/ui";

/** Refetch every place a meeting shows: the list, its page, My day, and the engagement it counts toward (the board too). */
export function useRefreshMeetings() {
  const queryClient = useQueryClient();
  return useCallback(
    (meetingId?: string) => {
      for (const key of [getListMeetingsQueryKey(), getGetMyDayQueryKey(), getGetMyDayCountQueryKey(), getListDealsQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
      void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).endsWith("/engagement") });
      if (meetingId) void queryClient.invalidateQueries({ queryKey: getGetMeetingQueryKey(meetingId) });
    },
    [queryClient],
  );
}

export function errorText(error: unknown, fallback: string): string {
  return isApiError(error) ? error.message : error instanceof Error ? error.message : fallback;
}

/** Changes a rep makes to a meeting, with the confirmation, an undo where it helps, and the refresh. */
export function useMeetingActions() {
  const refresh = useRefreshMeetings();
  const save = useCallback(
    async (meetingId: string, change: MeetingChange, done = "Saved", undo?: MeetingChange) => {
      try {
        await updateMeeting(meetingId, change);
        refresh(meetingId);
        toast.success(done, undo ? { duration: 8000, action: { label: "Undo", onClick: () => void updateMeeting(meetingId, undo).then(() => refresh(meetingId)) } } : undefined);
        return true;
      } catch (error) {
        toast.error(errorText(error, "That didn't save"));
        return false;
      }
    },
    [refresh],
  );
  return {
    save,
    refresh,
    /** Held, no-show, rescheduled or cancelled (or back to nothing logged). */
    setOutcome: (meetingId: string, status: string, label: string, previous: string) =>
      save(meetingId, { status }, status === "scheduled" ? "Outcome cleared" : `Marked ${label.toLowerCase()}`, { status: previous }),
  };
}

export type MeetingActions = ReturnType<typeof useMeetingActions>;

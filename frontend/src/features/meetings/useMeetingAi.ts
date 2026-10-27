import { useMutation } from "@tanstack/react-query";

import { researchMore, runIntel, scoreMeeting, writeBrief, writeStory } from "@/shared/api/legacyMeetings";
import { toast } from "@/shared/ui";
import { errorText, useRefreshMeetings } from "./useMeetingActions";

/** The AI work behind a meeting: each runs on the server for a while, then the page refreshes. */
export function useMeetingAi(meetingId: string) {
  const refresh = useRefreshMeetings();
  const done = (message: string) => () => {
    refresh(meetingId);
    toast.success(message);
  };
  const failed = (fallback: string) => (error: unknown) => toast.error(errorText(error, fallback));
  return {
    brief: useMutation({ mutationFn: () => writeBrief(meetingId), onSuccess: done("The brief is ready"), onError: failed("The brief didn't finish") }),
    intel: useMutation({ mutationFn: () => runIntel(meetingId), onSuccess: done("Web intel is in"), onError: failed("Web intel didn't finish") }),
    story: useMutation({ mutationFn: () => writeStory(meetingId), onSuccess: done("The demo story is ready"), onError: failed("The story didn't finish") }),
    more: useMutation({
      mutationFn: () => researchMore(meetingId),
      onSuccess: (result) => {
        refresh(meetingId);
        const filled = Number(result.filled ?? 0);
        toast.success(filled ? `Filled ${filled} research ${filled === 1 ? "gap" : "gaps"}` : String(result.message ?? "Nothing new found"));
      },
      onError: failed("Research didn't finish"),
    }),
    score: useMutation({
      mutationFn: (notes: string) => scoreMeeting(meetingId, notes),
      onSuccess: done("Scored, with minutes and next steps drafted"),
      onError: failed("Scoring didn't finish"),
    }),
  };
}

export type MeetingAi = ReturnType<typeof useMeetingAi>;

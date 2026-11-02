import { useQueryClient } from "@tanstack/react-query";

import {
  getGetFeedbackQueryKey,
  getGetFeedbackSummaryQueryKey,
  useDismissFeedbackDuplicate,
  useEditFeedback,
  useMarkFeedbackDuplicate,
  useMoveFeedback,
  useReadFeedbackAgain,
} from "@/shared/api/generated/feedback/feedback";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";

/** Every change to a task: says what went wrong, and refreshes the tabs and the sidebar's count. */
export function useBoard() {
  const queryClient = useQueryClient();
  const mutation = {
    onSuccess: () => Promise.all([queryClient.invalidateQueries({ queryKey: getGetFeedbackQueryKey() }), queryClient.invalidateQueries({ queryKey: getGetFeedbackSummaryQueryKey() })]),
    onError: (error: unknown) => toast.error(isApiError(error) ? error.message : "That didn't save"),
  };
  const move = useMoveFeedback({ mutation });
  const edit = useEditFeedback({ mutation });
  const duplicate = useMarkFeedbackDuplicate({ mutation });
  const dismiss = useDismissFeedbackDuplicate({ mutation });
  const readAgain = useReadFeedbackAgain({ mutation });
  return { move, edit, duplicate, dismiss, readAgain, busy: move.isPending || edit.isPending || duplicate.isPending || dismiss.isPending || readAgain.isPending };
}

export type Board = ReturnType<typeof useBoard>;

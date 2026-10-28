import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { useRefreshProspects } from "@/features/prospects/useRefreshProspects";
import { useRefreshTasks } from "@/features/tasks/useTaskActions";
import {
  getGetProspectSequencesQueryKey,
  getGetSequenceDetailQueryKey,
  getGetSequenceResultsQueryKey,
  getListSequencePeopleQueryKey,
  getListSequencesQueryKey,
} from "@/shared/api/generated/sequences/sequences";

/**
 * After someone joins, leaves, pauses or moves on in a sequence: the sequence's lists and numbers, the prospect's
 * Outreach tab and record, and every list of tasks (a manual step is a task on someone's My day).
 */
export function useRefreshSequences() {
  const queryClient = useQueryClient();
  const refreshProspects = useRefreshProspects();
  const refreshTasks = useRefreshTasks();
  return useCallback(
    ({ sequenceId, prospectId }: { sequenceId?: string | null; prospectId?: string | null } = {}) => {
      const keys = [
        getListSequencesQueryKey(),
        ...(sequenceId ? [getGetSequenceDetailQueryKey(sequenceId), getListSequencePeopleQueryKey(sequenceId), getGetSequenceResultsQueryKey(sequenceId)] : []),
        ...(prospectId ? [getGetProspectSequencesQueryKey(prospectId)] : []),
      ];
      for (const key of keys) void queryClient.invalidateQueries({ queryKey: key });
      // Several people changed at once: every prospect's Outreach tab that's loaded.
      if (!prospectId) {
        const tab = getGetProspectSequencesQueryKey("")[0];
        void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).startsWith(tab) });
      }
      refreshProspects(prospectId ?? undefined);
      refreshTasks();
    },
    [queryClient, refreshProspects, refreshTasks],
  );
}

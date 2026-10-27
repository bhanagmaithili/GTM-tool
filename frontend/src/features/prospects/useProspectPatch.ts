import { useQueryClient } from "@tanstack/react-query";

import type { ProspectDetail, ProspectPatch } from "@/shared/api/generated/model";
import {
  getGetProspectHistoryQueryKey,
  getGetProspectQueryKey,
  getListProspectsQueryKey,
  useUpdateProspect,
} from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";

export type ProspectField = Exclude<keyof ProspectPatch, "version">;
export type SaveProspect = <F extends ProspectField>(field: F, value: ProspectPatch[F]) => Promise<void>;

/**
 * Save one field of a prospect. Only that field is sent, with the version it
 * was based on, so two people editing different fields never clobber each other.
 */
export function useProspectPatch(prospect: ProspectDetail): SaveProspect {
  const queryClient = useQueryClient();
  const update = useUpdateProspect();
  return async (field, value) => {
    try {
      const saved = await update.mutateAsync({ prospectId: prospect.id, data: { version: prospect.version, [field]: value } });
      queryClient.setQueryData(getGetProspectQueryKey(prospect.id), saved);
      void queryClient.invalidateQueries({ queryKey: getGetProspectHistoryQueryKey(prospect.id) });
      void queryClient.invalidateQueries({ queryKey: getListProspectsQueryKey() });
    } catch (error) {
      if (isApiError(error) && error.status === 409) {
        toast.error("Someone else just changed this prospect", { description: "Their version is loaded now; make your edit again." });
        void queryClient.invalidateQueries({ queryKey: getGetProspectQueryKey(prospect.id) });
      } else {
        toast.error(isApiError(error) ? error.message : "Couldn't save that change");
      }
      throw error;
    }
  };
}

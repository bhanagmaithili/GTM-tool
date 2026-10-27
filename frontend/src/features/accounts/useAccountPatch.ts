import { useQueryClient } from "@tanstack/react-query";

import {
  getGetAccountHistoryQueryKey,
  getGetAccountQueryKey,
  getListAccountsQueryKey,
  useUpdateAccount,
} from "@/shared/api/generated/accounts/accounts";
import type { AccountDetail, AccountPatch } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";

type Editable = Exclude<keyof AccountPatch, "version">;

/**
 * Save one field of an account. Only that field is sent, with the version it
 * was based on, so two people editing different fields never clobber each other.
 */
export function useAccountPatch(account: AccountDetail) {
  const queryClient = useQueryClient();
  const update = useUpdateAccount();
  return async (field: Editable, value: AccountPatch[Editable]) => {
    try {
      const saved = await update.mutateAsync({ accountId: account.id, data: { version: account.version, [field]: value } });
      queryClient.setQueryData(getGetAccountQueryKey(account.id), saved);
      void queryClient.invalidateQueries({ queryKey: getGetAccountHistoryQueryKey(account.id) });
      void queryClient.invalidateQueries({ queryKey: getListAccountsQueryKey() });
    } catch (error) {
      if (isApiError(error) && error.status === 409) {
        toast.error("Someone else just changed this account", { description: "Their version is loaded now; make your edit again." });
        void queryClient.invalidateQueries({ queryKey: getGetAccountQueryKey(account.id) });
      } else {
        toast.error(isApiError(error) ? error.message : "Couldn't save that change");
      }
      throw error;
    }
  };
}

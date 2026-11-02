import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { getGetMyPreferenceQueryKey, useGetMyPreference, useSetMyPreference } from "@/shared/api/generated/me/me";
import type { Preference } from "@/shared/api/generated/model";

/**
 * A setting that belongs to the signed-in person (a table layout, a saved
 * view), kept on the server so it follows them to every device. Until the
 * server answers, the fallback is used; a change shows at once and saves in
 * the background. The third value says the server has answered, for what can't
 * be decided on the fallback.
 */
export function usePreference<T>(key: string, fallback: T): [T, (value: T) => void, boolean] {
  const queryClient = useQueryClient();
  const queryKey = getGetMyPreferenceQueryKey(key);
  const stored = useGetMyPreference(key, { query: { staleTime: Infinity, retry: false } });
  const { mutate } = useSetMyPreference({
    mutation: { onError: () => void queryClient.invalidateQueries({ queryKey }) },
  });

  const value = stored.data?.value;
  const set = useCallback(
    (next: T) => {
      queryClient.setQueryData<Preference>(getGetMyPreferenceQueryKey(key), { key, value: next });
      mutate({ key, data: { value: next } });
    },
    [key, mutate, queryClient],
  );
  return [value === null || value === undefined ? fallback : (value as T), set, stored.isFetched];
}

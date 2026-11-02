import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { resolveIntentAlert, snoozeIntentAlert } from "@/shared/api/generated/intent/intent";
import { isApiError } from "@/shared/api/http";
import { toast } from "@/shared/ui";

const DEALS = /^\/api\/v2\/(deals|intent)/;
const WEEK = 7 * 86_400_000;

export function useAlertActions(onDone: () => void) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const act = async (work: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await work();
      void queryClient.invalidateQueries({ predicate: (query) => typeof query.queryKey[0] === "string" && DEALS.test(query.queryKey[0]) });
      toast.success(done);
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't update the alert");
    } finally {
      setBusy(false);
    }
  };
  return {
    busy,
    resolve: (alertId: string) => act(() => resolveIntentAlert(alertId, {}), "Marked as dealt with"),
    snooze: (alertId: string) => act(() => snoozeIntentAlert(alertId, { until: new Date(Date.now() + WEEK).toISOString().slice(0, 10) }), "Snoozed for a week"),
  };
}

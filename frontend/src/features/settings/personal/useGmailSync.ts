import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { isApiError } from "@/shared/api/http";
import { personalConnectUrl, personalSync, syncPersonalNow } from "@/shared/api/legacyIntegrations";
import { toast } from "@/shared/ui";

const TEN_SECONDS = 10_000;
const TEN_MINUTES = 10 * 60_000;
const WATCH_FOR = 5 * 60_000;
export const SYNC_KEY = ["settings-personal-sync"];

/** One Google sign-in connects Gmail, the calendar and sending; reconnecting asks again for whatever is missing. */
export async function connectGoogle() {
  try {
    window.location.href = (await personalConnectUrl()).url;
  } catch (error) {
    toast.error(isApiError(error) ? error.message : "Couldn't start the Google connection");
  }
}

/** Your Gmail sync, and a "Sync now" that waits for the run it asked for instead of reporting an earlier run's problem. */
export function useGmailSync() {
  const queryClient = useQueryClient();
  const [requested, setRequested] = useState<{ at: number; earlier: string | null } | null>(null);
  const status = useQuery({ queryKey: SYNC_KEY, queryFn: personalSync, refetchInterval: requested ? TEN_SECONDS : TEN_MINUTES });
  const sync = status.data;
  useEffect(() => {
    if (!requested || !sync) return;
    const ran = (sync.last_sync_epoch ?? 0) * 1000 > requested.at;
    const failed = Boolean(sync.last_error) && sync.last_error !== requested.earlier;
    if (!ran && !failed) {
      // Nothing reported back for minutes: stop watching; the next scheduled sync picks it up.
      if (Date.now() - requested.at > WATCH_FOR) setRequested(null);
      return;
    }
    setRequested(null);
    if (sync.last_error) toast.error("The sync stopped", { description: sync.last_error });
    else toast.success("Sync finished", { description: "Your latest email and meetings are in." });
  }, [sync, requested, status.dataUpdatedAt]);

  const syncNow = async () => {
    try {
      await syncPersonalNow();
      setRequested({ at: Date.now(), earlier: sync?.last_error ?? null });
      toast.success("Sync started", { description: "This page shows when it's done." });
      void queryClient.invalidateQueries({ queryKey: SYNC_KEY });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start a sync");
    }
  };
  return { status, sync, syncing: Boolean(requested), syncNow };
}

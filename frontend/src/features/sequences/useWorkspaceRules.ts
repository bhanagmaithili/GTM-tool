import type { SendingSettings, SequenceDetail } from "@/shared/api/generated/model";
import { useGetOutreachSettings } from "@/shared/api/generated/outreach/outreach";
import { useGetSendingSettings } from "@/shared/api/generated/sequences/sequences";

/** The rules a sequence falls back on. A reviewed campaign runs in the Outreach window, Monday to Friday, not the workspace's. */
export function useWorkspaceRules(detail: SequenceDetail): SendingSettings | undefined {
  const sending = useGetSendingSettings({ query: { staleTime: 5 * 60_000 } });
  const outreach = useGetOutreachSettings({ query: { enabled: Boolean(detail.reviewed), staleTime: 5 * 60_000 } });
  if (detail.reviewed && sending.data && outreach.data) return { ...sending.data.settings, window_start: outreach.data.window_start, window_end: outreach.data.window_end, days: [0, 1, 2, 3, 4] };
  return sending.data?.settings;
}

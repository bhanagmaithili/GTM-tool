import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { useGetLeadSources } from "@/shared/api/generated/intake/intake";
import { channelLabel } from "@/shared/lib/channels";

const FIVE_MINUTES = 5 * 60_000;
/** Where the channels and each one's options are edited (anyone signed in may). */
export const CHANNELS_SETTINGS = "/settings/fields?field=deal.marketing_source";

/** The workspace's marketing channels, each with its own options (the same list the deal options carry). */
export function useMarketingChannels(enabled = true) {
  return useGetLeadSources({ query: { staleTime: FIVE_MINUTES, enabled } }).data;
}

/** "LinkedIn Ads · Q4 Lead Gen" for a stored channel, in the workspace's names. */
export function useChannelLabel(enabled = true): (value: string | null | undefined) => string {
  const channels = useMarketingChannels(enabled);
  return useCallback((value) => channelLabel(value, channels), [channels]);
}

/** After editing the lists in another tab, the channel dropdowns here refresh when this tab is back in focus. */
export function useRefreshChannelsOnReturn(): () => void {
  const queryClient = useQueryClient();
  return useCallback(() => {
    const refresh = () => {
      void queryClient.invalidateQueries({ predicate: (query) => /\/(options|sources)$/.test(String(query.queryKey[0])) });
    };
    window.addEventListener("focus", refresh, { once: true });
  }, [queryClient]);
}

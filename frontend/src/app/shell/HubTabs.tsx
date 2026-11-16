import { NavLink, useLocation } from "react-router-dom";

import { useListCommunityCards } from "@/shared/api/generated/community/community";
import { useListMarketingSignals } from "@/shared/api/generated/intent/intent";
import { cn } from "@/shared/lib/cn";
import { useMe } from "@/shared/session/me";
import { meCan } from "@/shared/session/can";
import { canSeeTeam } from "@/features/marketing/myday/tabs";
import { isAdminRole } from "@/shared/session/roles";
import { hubFor, tabActive, tabsHere, type HubTab } from "./hubs";

const hasRows = (data: unknown): boolean => (Array.isArray(data) ? data.length > 0 : Array.isArray((data as { items?: unknown[] } | null)?.items) && ((data as { items: unknown[] }).items.length ?? 0) > 0);

/** Which feed tabs have something in them: until a feed has data its tab stays hidden (no switch exists; an empty feed is the default). Read-only, one small list each. */
function useFeeds(enabled: boolean) {
  const cards = useListCommunityCards({}, { query: { enabled, staleTime: 120_000 } });
  const signals = useListMarketingSignals({ limit: 1 }, { query: { enabled, staleTime: 120_000 } });
  return { community: hasRows(cards.data), replies: hasRows(signals.data) };
}

/** The tab strip of a Marketing hub: links to the hub's pages, shown over any page that belongs to a hub with more than one tab this person can open. */
export function HubTabs() {
  const { pathname, search } = useLocation();
  const { data: me } = useMe();
  const hub = hubFor(pathname);
  const feeds = useFeeds(hub !== null);
  if (!hub || !me) return null;
  const leader = canSeeTeam(me.role, isAdminRole(me.role));
  const allowed = (tab: HubTab) => (!tab.leader || leader) && (!tab.capability || meCan(me, tab.capability)) && (!tab.anyCapability || tab.anyCapability.some((capability) => meCan(me, capability))) && (!tab.feed || feeds[tab.feed] || pathname.startsWith(tab.to));
  const tabs = tabsHere(hub).filter(allowed);
  if (tabs.length < 2) return null;
  return (
    <nav aria-label={hub.label} className="flex gap-1 overflow-x-auto border-b border-line px-4 pt-2 sm:px-6">
      {tabs.map((tab) => {
        const active = tabActive(tab, pathname, search, tabs);
        return (
          <NavLink key={tab.to} to={tab.to} aria-current={active ? "page" : undefined} className={cn("whitespace-nowrap rounded-t-md border-b-2 px-3 py-2 text-sm", active ? "border-accent font-medium text-fg" : "border-transparent text-fg-muted hover:text-fg")}>
            {tab.label}
          </NavLink>
        );
      })}
    </nav>
  );
}

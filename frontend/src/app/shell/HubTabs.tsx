import { Link, useLocation } from "react-router-dom";

import { cn } from "@/shared/lib/cn";
import { useMe } from "@/shared/session/me";
import { meCan } from "@/shared/session/can";
import { canSeeTeam } from "@/features/marketing/myday/tabs";
import { isAdminRole } from "@/shared/session/roles";
import { hubFor, NEW_LAYOUT_PARENTS, newMarketingHubs, tabActive, tabsHere, MARKETING_HUBS, type HubTab } from "./hubs";
import { useMarketingMenu } from "./useMarketingMenu";

/** The tab strip of a Marketing hub: links to the hub's pages, shown over any page that belongs to a hub with more than one tab this person can open. */
export function HubTabs() {
  const { pathname, search } = useLocation();
  const { data: me } = useMe();
  const menu = useMarketingMenu("marketing");
  const hub = hubFor(pathname, menu?.new_menu ? newMarketingHubs(menu).filter((h) => !NEW_LAYOUT_PARENTS.includes(h.key)) : MARKETING_HUBS);
  if (!hub || !me) return null;
  const leader = canSeeTeam(me.role, isAdminRole(me.role));
  const allowed = (tab: HubTab) => (!tab.leader || leader) && (!tab.capability || meCan(me, tab.capability)) && (!tab.anyCapability || tab.anyCapability.some((capability) => meCan(me, capability)));
  const tabs = tabsHere(hub).filter(allowed);
  if (tabs.length < 2) return null;
  return (
    <nav aria-label={hub.label} className="flex gap-1 overflow-x-auto border-b border-line px-4 pt-2 sm:px-6">
      {tabs.map((tab) => {
        const active = tabActive(tab, pathname, search, tabs);
        return (
          <Link key={tab.to} to={tab.to} aria-current={active ? "page" : undefined} className={cn("whitespace-nowrap rounded-t-md border-b-2 px-3 py-2 text-sm", active ? "border-accent font-medium text-fg" : "border-transparent text-fg-muted hover:text-fg")}>
            {tab.label}
          </Link>
        );
      })}
    </nav>
  );
}

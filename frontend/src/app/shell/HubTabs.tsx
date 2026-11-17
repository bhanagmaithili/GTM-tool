import { NavLink, useLocation } from "react-router-dom";

import { cn } from "@/shared/lib/cn";
import { useMe } from "@/shared/session/me";
import { meCan } from "@/shared/session/can";
import { hubFor, tabsHere, type HubTab } from "./hubs";

/** The tab strip of a Marketing hub: links to the hub's pages, shown over any page that belongs to a hub with more than one tab this person can open. */
export function HubTabs() {
  const { pathname } = useLocation();
  const { data: me } = useMe();
  const hub = hubFor(pathname);
  if (!hub || !me) return null;
  const allowed = (tab: HubTab) => (!tab.capability || meCan(me, tab.capability)) && (!tab.anyCapability || tab.anyCapability.some((capability) => meCan(me, capability)));
  const tabs = tabsHere(hub).filter(allowed);
  if (tabs.length < 2) return null;
  return (
    <nav aria-label={hub.label} className="flex gap-1 overflow-x-auto border-b border-line px-4 pt-2 sm:px-6">
      {tabs.map((tab) => {
        const active = [tab.to, ...(tab.also ?? [])].some((path) => (tab.exact ? pathname === path : pathname === path || pathname.startsWith(`${path}/`)));
        return (
          <NavLink key={tab.to} to={tab.to} aria-current={active ? "page" : undefined} className={cn("whitespace-nowrap rounded-t-md border-b-2 px-3 py-2 text-sm", active ? "border-accent font-medium text-fg" : "border-transparent text-fg-muted hover:text-fg")}>
            {tab.label}
          </NavLink>
        );
      })}
    </nav>
  );
}

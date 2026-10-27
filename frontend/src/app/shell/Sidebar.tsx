import { useQuery } from "@tanstack/react-query";
import { PanelLeftClose, PanelLeftOpen, Search, Settings, Sparkles, UsersRound, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";

import { getTaskCount } from "@/shared/api/generated/tasks/tasks";
import { cn } from "@/shared/lib/cn";
import { useCan, useMe } from "@/shared/session/me";
import { Button, Kbd, Tooltip } from "@/shared/ui";
import { AccountMenu } from "./AccountMenu";
import { useZippy } from "./legacy";
import { NAV, hrefFor, isActive } from "./nav";
import { Notifications } from "./Notifications";
import { QuickCreate } from "./QuickCreate";

const IS_MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

interface RowProps {
  icon: LucideIcon;
  label: string;
  collapsed: boolean;
  active?: boolean;
  count?: number;
  to?: string;
  onClick?: () => void;
}

function Row({ icon: Icon, label, collapsed, active = false, count, to, onClick }: RowProps) {
  const className = cn(
    "group/nav flex h-7 w-full items-center gap-2 rounded-md px-2 text-sm transition-colors",
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
    active ? "bg-surface-overlay font-medium text-fg" : "text-fg-muted hover:bg-surface-overlay hover:text-fg",
    collapsed && "justify-center px-0",
  );
  const body: ReactNode = (
    <>
      <Icon className={cn("size-4 shrink-0", active ? "text-fg" : "text-fg-subtle group-hover/nav:text-fg-muted")} />
      {collapsed ? null : <span className="min-w-0 flex-1 truncate text-left">{label}</span>}
      {count && !collapsed ? <span className="text-xs text-fg-subtle tabular-nums">{count > 99 ? "99+" : count}</span> : null}
    </>
  );
  const element = to ? (
    <NavLink to={to} className={className} aria-current={active ? "page" : undefined} onClick={onClick}>
      {body}
    </NavLink>
  ) : (
    <button type="button" className={className} onClick={onClick}>
      {body}
    </button>
  );
  return collapsed ? <Tooltip content={label} side="right">{element}</Tooltip> : element;
}

interface SidebarProps {
  collapsed?: boolean;
  onToggleCollapsed?: () => void;
  onOpenSearch: () => void;
  /** Called after a navigation, so the mobile drawer can close. */
  onNavigate?: () => void;
  className?: string;
}

export function Sidebar({ collapsed = false, onToggleCollapsed, onOpenSearch, onNavigate, className }: SidebarProps) {
  const { pathname } = useLocation();
  const flags = useMe().data?.flags ?? [];
  const zippy = useZippy();
  const canManageTeam = useCan("manage_team");
  const tasks = useQuery({
    queryKey: ["shell", "open-tasks"],
    // What's yours to do now (overdue or due today), not every open task: a number worth acting on.
    queryFn: ({ signal }) => getTaskCount({ tz: Intl.DateTimeFormat().resolvedOptions().timeZone }, { signal }),
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
    staleTime: 30_000,
  });

  return (
    <div data-ui="" className={cn("flex h-full flex-col bg-sidebar font-ui text-sm text-fg", collapsed ? "w-14" : "w-60", className)}>
      <div className={cn("flex h-12 shrink-0 items-center gap-2 px-3", collapsed && "justify-center px-0")}>
        <img src="/beacon-logo.jpg" alt="" className="size-6 shrink-0 rounded-md" />
        {collapsed ? null : <span className="min-w-0 flex-1 truncate font-semibold tracking-tight">Beacon</span>}
        {collapsed ? null : <Notifications />}
        {onToggleCollapsed && !collapsed ? (
          <Tooltip content="Collapse sidebar" side="bottom">
            <Button variant="ghost" size="icon" aria-label="Collapse sidebar" onClick={onToggleCollapsed}>
              <PanelLeftClose />
            </Button>
          </Tooltip>
        ) : null}
      </div>

      <div className={cn("flex shrink-0 gap-1.5 px-3 pb-3", collapsed && "flex-col items-center px-0")}>
        {collapsed ? (
          <>
            {onToggleCollapsed ? (
              <Tooltip content="Expand sidebar" side="right">
                <Button variant="ghost" size="icon" aria-label="Expand sidebar" onClick={onToggleCollapsed}>
                  <PanelLeftOpen />
                </Button>
              </Tooltip>
            ) : null}
            <Tooltip content="Search" side="right">
              <Button variant="ghost" size="icon" aria-label="Search" onClick={onOpenSearch}>
                <Search />
              </Button>
            </Tooltip>
            <Notifications />
          </>
        ) : (
          <button
            type="button"
            onClick={onOpenSearch}
            className="flex h-7 min-w-0 flex-1 items-center gap-2 rounded-md border border-line bg-surface px-2 text-sm text-fg-subtle shadow-card hover:text-fg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Search className="size-3.5 shrink-0" />
            <span className="flex-1 truncate text-left">Search</span>
            <Kbd>{IS_MAC ? "⌘K" : "Ctrl K"}</Kbd>
          </button>
        )}
        <QuickCreate />
      </div>

      <nav aria-label="Main" className={cn("min-h-0 flex-1 overflow-y-auto px-3 pb-3", collapsed && "px-2")}>
        {NAV.map((group, index) => (
          <div key={group.label ?? index} className={cn(index > 0 && "mt-4")}>
            {group.label && !collapsed ? <p className="mb-1 px-2 text-2xs font-medium text-fg-subtle">{group.label}</p> : null}
            <div className="flex flex-col gap-px">
              {group.items.map((item) => (
                  <Row
                    key={item.to}
                    icon={item.icon}
                    label={item.label}
                    collapsed={collapsed}
                    to={hrefFor(item, flags)}
                    active={isActive(item, pathname, flags)}
                    count={item.badge === "tasks" ? tasks.data?.due_now : undefined}
                    onClick={onNavigate}
                  />
                ))}
            </div>
          </div>
        ))}
      </nav>

      <div className={cn("flex shrink-0 flex-col gap-px border-t border-line p-3", collapsed && "items-center px-2")}>
        <Row icon={Sparkles} label="Ask Zippy" collapsed={collapsed} onClick={() => zippy.setOpen(true)} />
        {canManageTeam ? (
          <Row icon={UsersRound} label="Team" collapsed={collapsed} to="/team" active={pathname.startsWith("/team")} onClick={onNavigate} />
        ) : null}
        <Row icon={Settings} label="Settings" collapsed={collapsed} to="/settings" active={pathname.startsWith("/settings")} onClick={onNavigate} />
        <div className="mt-2">
          <AccountMenu collapsed={collapsed} />
        </div>
      </div>
    </div>
  );
}

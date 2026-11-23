import { ChevronDown, GraduationCap, MessageSquarePlus, MessagesSquare, PanelLeftClose, PanelLeftOpen, Search, Settings, Sparkles, UsersRound, type LucideIcon } from "lucide-react";
import { useLayoutEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, NavLink, useLocation } from "react-router-dom";

import { useGetFeedbackSummary } from "@/shared/api/generated/feedback/feedback";
import { useGetTraining } from "@/shared/api/generated/training/training";

import { useGetMyDayCount } from "@/shared/api/generated/my-day/my-day";
import { useGetDealCycleCount } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { useGetReviewCount } from "@/shared/api/generated/outreach/outreach";
import { useGetSourcingBadges } from "@/shared/api/generated/sourcing/sourcing";
import { cn } from "@/shared/lib/cn";
import { meCan } from "@/shared/session/can";
import { useCan, useMe } from "@/shared/session/me";
import { asWorkspace, isMirrored, setHomeWorkspace, setWorkingIn, useWorkingIn, workingIn, workspaceOfPath } from "@/shared/session/workspace";
import { Button, Kbd, Tooltip } from "@/shared/ui";
import { AccountMenu } from "./AccountMenu";
import { BeaconWordmark } from "./BeaconWordmark";
import { useZippy } from "@/features/zippy/context";
import { activePage, isActive, navFor, type NavItem } from "./nav";
import { useMarketingMenu } from "./useMarketingMenu";
import { PageHelp } from "@/features/training/TrainingPrompts";
import { Notifications } from "./Notifications";
import { QuickCreate } from "./QuickCreate";
import { WorkspaceSwitcher } from "./WorkspaceSwitcher";

const IS_MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

interface RowProps {
  icon: LucideIcon;
  label: string;
  collapsed: boolean;
  active?: boolean;
  count?: number;
  /** Something new here, with no number to it. */
  dot?: boolean;
  to?: string;
  onClick?: () => void;
  tour?: string;
  /** Tighter rows: used only inside the new Marketing layout, so Sales and Partnerships look the same. */
  dense?: boolean;
}

export function Row({ icon: Icon, label, collapsed, active = false, count, dot = false, to, onClick, tour, dense = false }: RowProps) {
  const className = cn(
    dense ? "group/nav flex h-6 w-full items-center gap-2 rounded-md px-2 text-sm transition-colors" : "group/nav flex h-7 w-full items-center gap-2 rounded-md px-2 text-sm transition-colors",
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
    active ? "bg-surface font-semibold text-accent shadow-[0_1px_2px_rgb(0_40_25/0.12),inset_3px_0_0_var(--ui-accent)]" : "text-fg-muted hover:bg-surface-overlay hover:text-fg",
    collapsed && "justify-center px-0",
  );
  const body: ReactNode = (
    <>
      <Icon className={cn("size-4 shrink-0", active ? "text-accent" : "text-fg-subtle group-hover/nav:text-fg-muted")} />
      {collapsed ? null : <span className="min-w-0 flex-1 truncate text-left">{label}</span>}
      {count && !collapsed ? <span className="rounded-full bg-secondary px-1.5 text-2xs font-semibold text-secondary-fg tabular-nums">{count > 99 ? "99+" : count}</span> : null}
      {dot ? <span aria-label="Something new" className="size-2 shrink-0 rounded-full bg-accent" /> : null}
    </>
  );
  const element = to ? (
    <NavLink to={to} className={className} aria-current={active ? "page" : undefined} onClick={onClick} data-tour={tour}>
      {body}
    </NavLink>
  ) : (
    <button type="button" className={className} onClick={onClick}>
      {body}
    </button>
  );
  return collapsed ? (
    <Tooltip content={label} side="right">
      {element}
    </Tooltip>
  ) : (
    element
  );
}

/** A page listed under a group header (the new Marketing menu): its own menu item, indented under the header, lit when it is the page on screen. Collapsed, only the group's icon row is shown. */
export function PagesRow({ item, active, collapsed, onNavigate, dense = false }: { item: NavItem; active: boolean; collapsed: boolean; onNavigate?: () => void; dense?: boolean }) {
  if (collapsed) return <Row icon={item.icon} label={item.label} collapsed to={item.to} active={active} onClick={onNavigate} dense={dense} />;
  return (
    <NavLink to={item.to} aria-current={active ? "page" : undefined} onClick={onNavigate}
      className={cn("flex w-full items-center rounded-md px-2 pl-3 text-sm transition-colors", dense ? "h-6" : "h-7", " focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring", active ? "bg-surface font-semibold text-accent shadow-[0_1px_2px_rgb(0_40_25/0.12),inset_3px_0_0_var(--ui-accent)]" : "text-fg-muted hover:bg-surface-overlay hover:text-fg")}>
      <span className="min-w-0 truncate">{item.label}</span>
    </NavLink>
  );
}

/** Everyone's way to say what's wrong or missing. Raised off the muted rows beneath it, so it's easy to spot. */
function GiveFeedback({ collapsed, onClick }: { collapsed: boolean; onClick: () => void }) {
  const button = (
    <Button size={collapsed ? "icon" : "md"} aria-label="Give feedback" data-tour="give-feedback" className={cn("mb-2", !collapsed && "w-full justify-start")} onClick={onClick}>
      <MessageSquarePlus className="text-accent" />
      {collapsed ? null : "Give feedback"}
    </Button>
  );
  return collapsed ? (
    <Tooltip content="Give feedback" side="right">
      {button}
    </Tooltip>
  ) : (
    button
  );
}

interface SidebarProps {
  collapsed?: boolean;
  onToggleCollapsed?: () => void;
  onOpenSearch: () => void;
  onGiveFeedback: () => void;
  /** Called after a navigation, so the mobile drawer can close. */
  onNavigate?: () => void;
  className?: string;
}

const PREVIOUS_KEY = "beacon_nav_previous_menu";
const PREVIOUS = "Previous menu";
/** What the person chose for the Previous menu (kept in this browser), or null when they have not chosen. */
function savedPrevious(): boolean | null {
  try {
    const v = window.localStorage.getItem(PREVIOUS_KEY);
    return v === "open" ? true : v === "closed" ? false : null;
  } catch {
    return null;
  }
}

export function Sidebar({ collapsed = false, onToggleCollapsed, onOpenSearch, onGiveFeedback, onNavigate, className }: SidebarProps) {
  const { pathname } = useLocation();
  const zippy = useZippy();
  const feedback = useGetFeedbackSummary({ query: { refetchInterval: 60_000 } });
  const training = useGetTraining({ query: { staleTime: 300_000 } });
  const canManageTeam = useCan("manage_users");
  const { data: me } = useMe();
  const reviewsSales = useCan("review_sales_sourcing");
  const reviewsPartners = useCan("review_partner_sourcing");
  const sourcing = useGetSourcingBadges({ query: { enabled: reviewsSales || reviewsPartners, refetchInterval: 60_000 } });
  // What "Do now" lists (due by tonight, up to a week late), not every open task: a number worth acting on.
  const review = useGetReviewCount({ tz: Intl.DateTimeFormat().resolvedOptions().timeZone }, { query: { refetchInterval: 60_000 } });
  const cycle = useGetDealCycleCount({ query: { refetchInterval: 60_000 } });
  const home = asWorkspace(me?.home_workspace);
  const workspace = useWorkingIn(home);
  const marketingMenu = useMarketingMenu(workspace);
  const [previousChoice, setPreviousChoice] = useState<boolean | null>(savedPrevious);
  const tall = typeof window === "undefined" || window.innerHeight >= 1000; // under 1000 px the Previous menu starts collapsed so Finance and the footer stay in view
  const togglePrevious = (open: boolean) => { setPreviousChoice(open); try { window.localStorage.setItem(PREVIOUS_KEY, open ? "open" : "closed"); } catch { /* no storage: the choice lasts until reload */ } };
  const dense = workspace === "marketing" && Boolean(marketingMenu?.new_menu); // tighter rows and gaps in the new Marketing layout only
  const queryClient = useQueryClient();
  // The bell and Inbox ask for the workspace shown here. On a fresh load of a shared page that's the person's home one, known once they load.
  useLayoutEffect(() => {
    setHomeWorkspace(home);
    if (me && workingIn() === null && home !== "sales") void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).startsWith("/api/v2/inbox") });
  }, [home, me, queryClient]);
  // A sales page with no partner version yet (Prospects, say) is Sales, so the menu says so.
  useLayoutEffect(() => {
    if (workspaceOfPath(pathname) === "sales" && !isMirrored(pathname)) setWorkingIn("sales");
  }, [pathname]);
  const due = useGetMyDayCount({ tz: Intl.DateTimeFormat().resolvedOptions().timeZone }, { query: { refetchInterval: 60_000, refetchOnWindowFocus: true, staleTime: 30_000 } });

  // The Previous menu is open when the person opened it, or when they have not chosen and the window is tall or one of its pages is on screen.
  const previousShown = (items: NavItem[]) => previousChoice ?? (tall || items.some((item) => isActive(item, pathname)));

  return (
    <div className={cn("theme-sidebar flex h-full flex-col overflow-y-auto bg-sidebar font-ui text-sm text-fg", collapsed ? "w-14" : "w-60", className)}>
      <div className={cn("flex h-12 shrink-0 items-center gap-2 px-3", collapsed && "justify-center px-0")}>
        {/* Collapsed, only the square mark fits. */}
        {collapsed ? <img src="/beacon-logo.jpg" alt="beacon.li" className="size-6 shrink-0 rounded-md" /> : <BeaconWordmark className="flex-1 px-1" />}
        {/* In the phone drawer (onNavigate set) the top bar already has "?". */}
        {collapsed || onNavigate ? null : <PageHelp />}
        {collapsed ? null : <Notifications />}
        {onToggleCollapsed && !collapsed ? (
          <Tooltip content="Collapse sidebar" side="bottom">
            <Button variant="ghost" size="icon" aria-label="Collapse sidebar" onClick={onToggleCollapsed}>
              <PanelLeftClose />
            </Button>
          </Tooltip>
        ) : null}
      </div>

      {(me?.workspaces?.length ?? 0) > 1 ? <WorkspaceSwitcher workspace={workspace} collapsed={collapsed} onNavigate={onNavigate} /> : null}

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
            {onNavigate ? null : <PageHelp />}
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

      <nav aria-label="Main" className={cn("min-h-48 flex-1 overflow-y-auto px-3 pb-3", collapsed && "px-2")}>
        {navFor((capability) => meCan(me, capability), workspace, me?.role, marketingMenu).map((group, index) => (
          <div key={group.label ?? index} className={cn(index > 0 && (dense ? "mt-2.5" : "mt-4"))}>
            {group.label === PREVIOUS && dense && !collapsed ? (
              <button type="button" aria-expanded={previousShown(group.items)} onClick={() => togglePrevious(!previousShown(group.items))} className="mb-1 flex w-full items-center gap-1 rounded px-2 text-left text-2xs font-medium text-fg-subtle hover:text-fg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                <span className="flex-1">{group.label}</span><ChevronDown className={cn("size-3 transition-transform", !previousShown(group.items) && "-rotate-90")} />
              </button>
            ) : group.label && !collapsed ? (group.to ? <Link to={group.to} onClick={onNavigate} className={cn("mb-1 block rounded px-2 text-2xs font-medium text-fg-subtle hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring", group.header && "uppercase tracking-wide")}>{group.label}</Link> : <p className={cn("mb-1 px-2 text-2xs font-medium text-fg-subtle", group.header && "uppercase tracking-wide")}>{group.label}</p>) : null}
            <div className={cn("flex flex-col gap-px", group.label === PREVIOUS && dense && !collapsed && !previousShown(group.items) && "hidden")}>
              {group.items.map((item) => item.plain ? <PagesRow key={item.to} item={item} active={activePage(group.items, pathname)?.to === item.to} collapsed={collapsed} onNavigate={onNavigate} dense={dense} /> : (
                <Row
                  key={item.to}
                  dense={dense}
                  icon={item.icon}
                  label={item.label}
                  collapsed={collapsed}
                  to={item.to}
                  tour={`nav-${item.to.slice(1).replace(/\//g, "-")}`}
                  active={isActive(item, pathname)}
                  count={item.badge === "due" ? due.data?.due_now : item.badge === "review" ? (review.data?.count ?? 0) + (cycle.data?.count ?? 0) : item.badge === "sales_sourcing" ? sourcing.data?.sales : item.badge === "partner_sourcing" ? sourcing.data?.partner : undefined}
                  onClick={onNavigate}
                />
              ))}
            </div>
          </div>
        ))}
      </nav>

      <div className={cn("flex shrink-0 flex-col gap-px border-t border-line", dense ? "p-2" : "p-3", collapsed && "items-center px-2")}>
        <GiveFeedback collapsed={collapsed} onClick={onGiveFeedback} />
        {feedback.data?.can_see ? <Row icon={MessagesSquare} label="Feedback" collapsed={collapsed} to="/feedback" active={pathname.startsWith("/feedback")} count={feedback.data.to_do} onClick={onNavigate} /> : null}
        <Row
          icon={Sparkles}
          label="Ask Zippy"
          collapsed={collapsed}
          onClick={() => {
            onNavigate?.();
            zippy.setOpen(true);
          }}
        />
        <Row icon={GraduationCap} label="Training" collapsed={collapsed} to="/training" tour="nav-training" active={pathname.startsWith("/training")} dot={Boolean(training.data?.has_new)} onClick={onNavigate} />
        {canManageTeam ? (
          <Row icon={UsersRound} label="Team" collapsed={collapsed} to="/settings/team" active={pathname.startsWith("/settings/team")} onClick={onNavigate} />
        ) : null}
        <Row
          icon={Settings}
          label="Settings"
          collapsed={collapsed}
          to="/settings"
          active={pathname.startsWith("/settings") && !pathname.startsWith("/settings/team")}
          onClick={onNavigate}
        />
        <div className="mt-2">
          <AccountMenu collapsed={collapsed} />
        </div>
      </div>
    </div>
  );
}

import {
  BriefcaseBusiness,
  Building2,
  CalendarDays,
  CalendarPlus,
  ChartColumnBig,
  CheckSquare,
  Database,
  KanbanSquare,
  ListChecks,
  Megaphone,
  Repeat,
  Sparkles,
  Sun,
  UserPlus,
  Users,
  type LucideIcon,
} from "lucide-react";

export interface CreateAction {
  label: string;
  hint: string;
  icon: LucideIcon;
  to: string;
  /** Only for admins on this pilot flag. */
  adminFlag?: string;
}

// The classic pages open their create forms from these query parameters.
export const CREATE_ACTIONS: CreateAction[] = [
  { label: "Deal", hint: "Add a pipeline opportunity", icon: BriefcaseBusiness, to: "/deals?new=deal" },
  { label: "Prospect", hint: "Add a person to work", icon: UserPlus, to: "/prospects?new=prospect" },
  { label: "Meeting", hint: "Log or schedule a call", icon: CalendarPlus, to: "/meetings?new=meeting" },
  { label: "Task", hint: "Assign a follow-up", icon: CheckSquare, to: "/tasks?new=task" },
  { label: "Companies", hint: "Find companies and add them as accounts", icon: Sparkles, to: "/accounts/find", adminFlag: "accounts_v2" },
];

export function createActionsFor(isAdmin: boolean, flags: readonly string[]): CreateAction[] {
  return CREATE_ACTIONS.filter((action) => !action.adminFlag || (isAdmin && flags.includes(action.adminFlag)));
}

export interface NavItem {
  label: string;
  icon: LucideIcon;
  /** The classic page. */
  to: string;
  /** The rebuilt page, for users its pilot flag is on for. */
  rebuilt?: { to: string; flag: string };
  /** Other paths that belong to this item, so it stays highlighted on its records. */
  also?: string[];
  /** "due": what My day's "Do now" lists. */
  badge?: "due";
}

export interface NavGroup {
  label?: string;
  items: NavItem[];
}

export const NAV: NavGroup[] = [
  {
    items: [
      // Tasks opens from My day ("All tasks"), so My day stays lit there.
      { label: "My day", icon: Sun, to: "/my-day", also: ["/tasks"], badge: "due" },
      { label: "Pipeline", icon: KanbanSquare, to: "/deals", also: ["/pipeline"] },
      { label: "Meetings", icon: CalendarDays, to: "/meetings", also: ["/pre-meeting-assistance"] },
    ],
  },
  {
    label: "Records",
    items: [
      {
        label: "Accounts",
        icon: Building2,
        to: "/account-sourcing",
        rebuilt: { to: "/accounts", flag: "accounts_v2" },
        also: ["/companies", "/import", "/accounts"],
      },
      { label: "Prospects", icon: Users, to: "/prospects", also: ["/prospecting", "/contacts", "/account-sourcing/contacts"] },
    ],
  },
  {
    label: "Engage",
    items: [
      { label: "Sequences", icon: Repeat, to: "/sequences" },
      { label: "Marketing inbound", icon: Megaphone, to: "/marketing-inbound" },
    ],
  },
  {
    label: "Insights",
    items: [
      { label: "Analytics", icon: ChartColumnBig, to: "/sales-analytics" },
      { label: "Data room", icon: Database, to: "/data-room" },
    ],
  },
];

/** Pages off the sidebar, opened from inside another page; search's "Go to" still offers them. */
export const MORE_PAGES: NavItem[] = [{ label: "Tasks", icon: ListChecks, to: "/tasks" }];

/** Paths whose pages are rebuilt: they lay themselves out instead of sitting in the classic content frame. */
const REBUILT_PREFIXES = ["/accounts", "/prospects", "/deals", "/sequences", "/my-day", "/tasks", "/meetings"];

export function isRebuiltPath(pathname: string): boolean {
  return REBUILT_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
}

export function hrefFor(item: NavItem, flags: readonly string[]): string {
  return item.rebuilt && flags.includes(item.rebuilt.flag) ? item.rebuilt.to : item.to;
}

export function isActive(item: NavItem, pathname: string, flags: readonly string[]): boolean {
  const paths = [hrefFor(item, flags), item.to, ...(item.also ?? [])];
  // Prospect records live under /account-sourcing/contacts, which mustn't light up Accounts.
  if (item.to === "/account-sourcing" && pathname.startsWith("/account-sourcing/contacts")) return false;
  return paths.some((path) => pathname === path || pathname.startsWith(`${path}/`));
}

/**
 * Send links into rebuilt pages: deals and prospects always (their classic
 * pages are gone), accounts when the user is on its pilot.
 */
export function preferRebuilt(link: string, flags: readonly string[]): string {
  const deal = /^\/(?:pipeline\?(?:.*&)?deal=|deals\/)([0-9a-f-]{36})(?:[&#].*)?$/i.exec(link);
  if (deal) return `/deals/${deal[1]}`;
  if (link === "/pipeline" || link.startsWith("/pipeline?")) return link.replace("/pipeline", "/deals");
  const prospect = /^\/(?:account-sourcing\/contacts|contacts)\/([0-9a-f-]{36})(?:[?#].*)?$/i.exec(link);
  if (prospect) return `/prospects/${prospect[1]}`;
  if (flags.includes("accounts_v2")) {
    const match = /^\/(?:account-sourcing|companies)\/([0-9a-f-]{36})(?:[?#].*)?$/i.exec(link);
    if (match) return `/accounts/${match[1]}`;
  }
  return link;
}

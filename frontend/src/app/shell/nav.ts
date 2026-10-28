import {
  BriefcaseBusiness,
  Building2,
  CalendarDays,
  CalendarPlus,
  ChartColumnBig,
  CheckSquare,
  Database,
  Inbox,
  KanbanSquare,
  ListChecks,
  Megaphone,
  Repeat,
  Sparkles,
  Sun,
  Target,
  UserPlus,
  Users,
  type LucideIcon,
} from "lucide-react";

export interface CreateAction {
  label: string;
  hint: string;
  icon: LucideIcon;
  to: string;
  /** Only for admins (company search spends provider credits). */
  adminOnly?: boolean;
  /** Not for the agency, which never sees deals. */
  teamOnly?: boolean;
}

// The classic pages open their create forms from these query parameters.
export const CREATE_ACTIONS: CreateAction[] = [
  { label: "Deal", hint: "Add a pipeline opportunity", icon: BriefcaseBusiness, to: "/deals?new=deal", teamOnly: true },
  { label: "Prospect", hint: "Add a person to work", icon: UserPlus, to: "/prospects?new=prospect" },
  { label: "Meeting", hint: "Log or schedule a call", icon: CalendarPlus, to: "/meetings?new=meeting" },
  { label: "Task", hint: "Assign a follow-up", icon: CheckSquare, to: "/tasks?new=task" },
  { label: "Companies", hint: "Find companies and add them as accounts", icon: Sparkles, to: "/accounts/find", adminOnly: true },
];

export function createActionsFor(isAdmin: boolean, inTeam = true): CreateAction[] {
  return CREATE_ACTIONS.filter((action) => (!action.adminOnly || isAdmin) && (!action.teamOnly || inTeam));
}

export interface NavItem {
  label: string;
  icon: LucideIcon;
  to: string;
  /** Other paths that belong to this item, so it stays highlighted on its records. */
  also?: string[];
  /** "due": what My day's "Do now" lists. */
  badge?: "due";
  /** The team's alone: off the agency's sidebar (gtm.platform.scope). */
  teamOnly?: boolean;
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
      { label: "Pipeline", icon: KanbanSquare, to: "/deals", also: ["/pipeline"], teamOnly: true },
      { label: "Meetings", icon: CalendarDays, to: "/meetings", also: ["/pre-meeting-assistance"] },
    ],
  },
  {
    label: "Records",
    items: [
      // The classic sourcing, companies and import pages redirect here.
      { label: "Accounts", icon: Building2, to: "/accounts", also: ["/account-sourcing", "/companies", "/import"] },
      { label: "Prospects", icon: Users, to: "/prospects", also: ["/prospecting", "/contacts", "/account-sourcing/contacts"] },
    ],
  },
  {
    label: "Engage",
    items: [
      { label: "Sequences", icon: Repeat, to: "/sequences" },
      { label: "Marketing inbound", icon: Megaphone, to: "/marketing-inbound", teamOnly: true },
    ],
  },
  {
    label: "Insights",
    items: [
      { label: "Analytics", icon: ChartColumnBig, to: "/sales-analytics", teamOnly: true },
      { label: "Sales plan", icon: Target, to: "/plan", teamOnly: true },
      { label: "Data room", icon: Database, to: "/data-room" },
    ],
  },
];

/** Pages off the sidebar, opened from inside another page; search's "Go to" still offers them. */
export const MORE_PAGES: NavItem[] = [
  { label: "Tasks", icon: ListChecks, to: "/tasks" },
  { label: "Inbox", icon: Inbox, to: "/inbox" },
];

/** Paths whose pages are rebuilt: they lay themselves out instead of sitting in the classic content frame. */
const REBUILT_PREFIXES = ["/accounts", "/prospects", "/deals", "/sequences", "/my-day", "/tasks", "/meetings", "/marketing-inbound", "/sales-analytics", "/settings", "/plan", "/inbox"];

export function isRebuiltPath(pathname: string): boolean {
  return REBUILT_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
}

/** The sidebar as someone sees it: the agency loses the team's pages, and a group left empty goes. */
export function navFor(inTeam: boolean): NavGroup[] {
  return NAV.map((group) => ({ ...group, items: group.items.filter((item) => inTeam || !item.teamOnly) })).filter((group) => group.items.length);
}

/** A team-only page (or one of its records), which the agency is sent away from. */
export function isTeamOnlyPath(pathname: string): boolean {
  return NAV.flatMap((group) => group.items)
    .filter((item) => item.teamOnly)
    .some((item) => [item.to, ...(item.also ?? [])].some((path) => pathname === path || pathname.startsWith(`${path}/`)));
}

export function isActive(item: NavItem, pathname: string): boolean {
  const paths = [item.to, ...(item.also ?? [])];
  // Prospect records live under /account-sourcing/contacts, which mustn't light up Accounts.
  if (item.to === "/accounts" && pathname.startsWith("/account-sourcing/contacts")) return false;
  return paths.some((path) => pathname === path || pathname.startsWith(`${path}/`));
}

/** Send links (search results, notifications) into the rebuilt pages: the classic ones are gone. */
export function preferRebuilt(link: string): string {
  const deal = /^\/(?:pipeline\?(?:.*&)?deal=|deals\/)([0-9a-f-]{36})(?:[&#].*)?$/i.exec(link);
  if (deal) return `/deals/${deal[1]}`;
  if (link === "/pipeline" || link.startsWith("/pipeline?")) return link.replace("/pipeline", "/deals");
  const prospect = /^\/(?:account-sourcing\/contacts|contacts)\/([0-9a-f-]{36})(?:[?#].*)?$/i.exec(link);
  if (prospect) return `/prospects/${prospect[1]}`;
  const account = /^\/(?:account-sourcing|companies)\/([0-9a-f-]{36})(?:[?#].*)?$/i.exec(link);
  if (account) return `/accounts/${account[1]}`;
  return link;
}

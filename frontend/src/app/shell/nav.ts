import { ScanLine, GraduationCap, BriefcaseBusiness, Building2, Calculator, CalendarDays, CalendarPlus, CalendarRange, ChartColumnBig, CheckSquare, Gauge, Database, Handshake, Inbox, KanbanSquare, ListChecks, Megaphone, Radar, Repeat, Sun, Target, UserPlus, Users, type LucideIcon, ClipboardCheck, CalendarCheck, History, ShieldCheck, BadgeCheck, Coins, SlidersHorizontal, HeartHandshake, MessagesSquare, Sprout, MessageSquareReply, Table2, Scale, Lightbulb, Library, Newspaper } from "lucide-react";

import { APPROVALS_CAPABILITIES } from "@/shared/session/roles";
import type { Workspace } from "@/shared/session/workspace";
import { isMarketingRole, marketingSalesMenu } from "./marketingFence";

export interface CreateAction {
  label: string;
  hint: string;
  icon: LucideIcon;
  to: string;
  /** Only for admins (company search spends provider credits). */
  adminOnly?: boolean;
}

// The classic pages open their create forms from these query parameters.
export const CREATE_ACTIONS: CreateAction[] = [
  { label: "Deal", hint: "Add a pipeline opportunity", icon: BriefcaseBusiness, to: "/deals?new=deal" },
  { label: "Prospect", hint: "Add prospect", icon: UserPlus, to: "/prospects?new=prospect" },
  { label: "Meeting", hint: "Log or schedule a call", icon: CalendarPlus, to: "/meetings?new=meeting" },
  { label: "Task", hint: "Assign a follow-up", icon: CheckSquare, to: "/tasks?new=task" },
];

export function createActionsFor(isAdmin: boolean): CreateAction[] {
  return CREATE_ACTIONS.filter((action) => !action.adminOnly || isAdmin);
}

export interface NavItem {
  label: string;
  icon: LucideIcon;
  to: string;
  /** Other paths that belong to this item, so it stays highlighted on its records. */
  also?: string[];
  /** "due": what My day's "Do now" lists. The others: accounts in that section's backlog needing an owner on priority. */
  badge?: "due" | "sales_sourcing" | "partner_sourcing" | "review";
  /** Only for admins and people with this permission. */
  capability?: string;
  /** Only for admins and people with any one of these permissions. */
  anyCapability?: string[];
  /** Lit only on its own path, not on the pages under it (the Marketing home sits above its inbox). */
  exact?: boolean;
}

export interface NavGroup {
  label?: string;
  items: NavItem[];
}

/** What a Finance account sees: the Approvals and Event spend pages and nothing else. The server refuses every other route to it, so this is only the menu. */
export const FINANCE_NAV: NavGroup[] = [{ items: [{ label: "Approvals", icon: BadgeCheck, to: "/approvals" }, { label: "Event spend", icon: Coins, to: "/events/spend" }] }];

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
      // The classic sourcing, companies and import pages redirect here.
      { label: "Accounts", icon: Building2, to: "/accounts", also: ["/account-sourcing", "/companies", "/import"] },
      { label: "Prospects", icon: Users, to: "/prospects", also: ["/prospecting", "/contacts", "/account-sourcing/contacts"] },
    ],
  },
  {
    label: "Sourcing",
    items: [
      { label: "Sales sourcing", icon: Radar, to: "/sales-sourcing", capability: "review_sales_sourcing", badge: "sales_sourcing" },
      { label: "Partner sourcing", icon: Radar, to: "/partner-sourcing", capability: "review_partner_sourcing", badge: "partner_sourcing" },
    ],
  },
  {
    label: "Engage",
    items: [
      { label: "Review & send", icon: ClipboardCheck, to: "/review-send", badge: "review" },
      { label: "Sequences", icon: Repeat, to: "/sequences" },
      { label: "Marketing inbound", icon: Megaphone, to: "/marketing-inbound" },
      { label: "Events", icon: CalendarRange, to: "/events" },
      { label: "Approvals", icon: BadgeCheck, to: "/approvals", anyCapability: APPROVALS_CAPABILITIES },
      { label: "Event spend", icon: Coins, to: "/events/spend", anyCapability: APPROVALS_CAPABILITIES },
    ],
  },
  {
    // What reps pull up to share with buyers or to quote from; it sits between the outreach and the numbers.
    label: "Tools",
    items: [
      { label: "Data room", icon: Database, to: "/data-room" },
      { label: "Pricing", icon: Calculator, to: "/pricing" },
    ],
  },
  {
    label: "Insights",
    items: [
      { label: "Day review", icon: CalendarCheck, to: "/day-review", capability: "view_day_review" },
      { label: "Analytics", icon: ChartColumnBig, to: "/sales-analytics" },
      { label: "Sales review", icon: CalendarRange, to: "/sales-review", capability: "view_sales_review" },
      { label: "Ownership health", icon: ShieldCheck, to: "/ownership-health", capability: "view_ownership_health" },
      { label: "Sales plan", icon: Target, to: "/plan" },
      { label: "Activity history", icon: History, to: "/activity-history" },
      { label: "Marketing dashboard", icon: Gauge, to: "/marketing-dashboard" },
    ],
  },
];

/**
 * The Partnerships workspace's menu (spec 46.3): the sales pages at /partners/ paths, plus Partner sourcing where it
 * already lives. The rest of 46.3's list joins as each part is built.
 */
export const PARTNER_NAV: NavGroup[] = [
  {
    items: [
      { label: "My day", icon: Sun, to: "/partners/my-day", also: ["/partners/tasks"], badge: "due" },
      { label: "Pipeline", icon: KanbanSquare, to: "/partners/deals" },
      { label: "Meetings", icon: CalendarDays, to: "/partners/meetings" },
      { label: "Accounts", icon: Handshake, to: "/partners/accounts" },
      { label: "Prospects", icon: Users, to: "/partners/prospects" },
    ],
  },
  {
    label: "Sourcing",
    items: [{ label: "Partner sourcing", icon: Radar, to: "/partner-sourcing", capability: "review_partner_sourcing", badge: "partner_sourcing" }],
  },
  {
    label: "Engage",
    items: [
      { label: "Review & send", icon: ClipboardCheck, to: "/partners/review-send", badge: "review" },
      { label: "Sequences", icon: Repeat, to: "/partners/sequences" },
      // Marketing leads the qualifier or a person put on the Partnership side. The whole workspace is for the partnerships team (admins included), so no extra gate.
      { label: "Marketing inbound", icon: Megaphone, to: "/partners/marketing-inbound" },
    ],
  },
  {
    // Partner reps get Tools too (Rakesh, 14 Nov); the pages themselves are built with the Data room and Pricing work.
    label: "Tools",
    items: [
      { label: "Data room", icon: Database, to: "/partners/data-room" },
      { label: "Pricing", icon: Calculator, to: "/partners/pricing" },
    ],
  },
  {
    label: "Insights",
    items: [
      { label: "Day review", icon: CalendarCheck, to: "/partners/day-review", capability: "view_day_review" },
      { label: "Activity history", icon: History, to: "/partners/activity-history" },
      { label: "My numbers", icon: ChartColumnBig, to: "/partners/my-numbers" },
      { label: "Analytics", icon: ChartColumnBig, to: "/partners/analytics" },
      { label: "Plan", icon: Target, to: "/partners/plan" },
      { label: "Training", icon: GraduationCap, to: "/training" },
    ],
  },
];

/** Marketing's menu (W1): the dashboard is home, the lead inbox beside it. Both read the same data as their Sales versions. */
export const MARKETING_NAV: NavGroup[] = [
  {
    items: [
      // My day (W2e): leads waiting on Sales and the person's own counts. Tasks has its own entry, so each lights only on its own page.
      { label: "My day", icon: Sun, to: "/marketing/my-day" },
      { label: "Tasks", icon: ListChecks, to: "/marketing/tasks" },
      { label: "Dashboard", icon: Gauge, to: "/marketing", exact: true },
      { label: "Calendar", icon: CalendarDays, to: "/marketing/calendar" },
      { label: "Marketing inbound", icon: Megaphone, to: "/marketing/inbound" },
      // The marketing plan: only for marketing admins (the CEO, and whoever is given the permission by name).
      { label: "Control panel", icon: SlidersHorizontal, to: "/marketing/control", capability: "marketing_admin" },
      { label: "Channel review", icon: CalendarCheck, to: "/marketing/review", capability: "marketing_admin" },
      // Content pieces (posts, newsletters, pages) waiting for a look; a separate page from the email-draft Review & send (R1).
      { label: "Review & send", icon: ClipboardCheck, to: "/marketing/review-send" },
      // Paid campaigns: audience, program, ad platform, Ad copy approved, and the draft and budget steps behind switches.
      { label: "Campaigns", icon: Megaphone, to: "/marketing/campaigns" },
      // Repeating content jobs (a weekly post): steps, an approver, and a run per period (S1). Marketing only.
      { label: "Sequences", icon: Repeat, to: "/marketing/sequences" },
      // Ideas per channel, decided on by the channel's owner; the next accepted one becomes a run's theme (X-8). Marketing only.
      { label: "Backlog", icon: Lightbulb, to: "/marketing/backlog" },
      { label: "Community", icon: MessagesSquare, to: "/marketing/community" },
      { label: "Directories", icon: Library, to: "/marketing/directories" },
      // The analyst and press list (#21): who we pitch, status, owner, last contact. Marketing only; nothing is sent from it.
      { label: "Press targets", icon: Newspaper, to: "/marketing/press-targets" },
      { label: "Newsletter replies", icon: MessageSquareReply, to: "/marketing/replies" },
      { label: "Tier 1 report", icon: Table2, to: "/marketing/tier1-report" },
      // Events is a page both workspaces share (Abhinav's team runs it); no permission is added here, the page keeps its own roles.
      { label: "Events", icon: CalendarRange, to: "/events" },
      // The booth phone screen (the same /events/during page the event's own button opens), for people who may capture leads; the hot-lead alert goes to whoever captured.
      { label: "Booth capture", icon: ScanLine, to: "/events/during", capability: "work_event_leads" },
      { label: "Approvals", icon: BadgeCheck, to: "/approvals", anyCapability: APPROVALS_CAPABILITIES },
      { label: "Event spend", icon: Coins, to: "/events/spend", anyCapability: APPROVALS_CAPABILITIES },
    ],
  },
  // Customers, one group: what each has agreed to let us use (P-18), the asks we make to them (P-10), what happens after go-live (P-13), and the approved numbers and claims content may use (P-27).
  {
    label: "Customers",
    items: [
      { label: "Permissions", icon: ShieldCheck, to: "/marketing/permissions" },
      { label: "Advocacy asks", icon: HeartHandshake, to: "/marketing/advocacy-asks" },
      { label: "Expansion", icon: Sprout, to: "/marketing/expansion" },
      { label: "Approved facts", icon: ClipboardCheck, to: "/marketing/approved-facts" },
      { label: "Competitor claims", icon: Scale, to: "/marketing/competitor-claims" },
    ],
  },
  { label: "Insights", items: [{ label: "Training", icon: GraduationCap, to: "/training" }] },
];

/** The menu of every workspace in the registry. */
const WORKSPACE_NAV: Record<Workspace, NavGroup[]> = { sales: NAV, partner: PARTNER_NAV, marketing: MARKETING_NAV };

// Partner pages are only for the partnerships team (spec 46.1), so Sales never lists one.
const PARTNER_ONLY = new Set(["/partner-sourcing"]);

/** The sidebar as this person sees it in a workspace: items they may open, and no group left empty. */
export function navFor(can: (capability: string) => boolean, workspace: Workspace = "sales", role?: string): NavGroup[] {
  // Marketing people look at Sales' pipeline, accounts and prospects and nothing else of it (Rakesh, 16 Nov).
  if (workspace === "sales" && isMarketingRole(role)) return marketingSalesMenu(NAV);
  const groups = workspace !== "sales" ? WORKSPACE_NAV[workspace] : NAV.map((group) => ({ ...group, items: group.items.filter((item) => !PARTNER_ONLY.has(item.to)) }));
  const allowed = (item: NavItem) => (!item.capability || can(item.capability)) && (!item.anyCapability || item.anyCapability.some((capability) => can(capability)));
  return groups.map((group) => ({ ...group, items: group.items.filter(allowed) })).filter((group) => group.items.length > 0);
}

/** Pages off the sidebar, opened from inside another page; search's "Go to" still offers them. */
export const MORE_PAGES: NavItem[] = [
  { label: "Tasks", icon: ListChecks, to: "/tasks" },
  { label: "Inbox", icon: Inbox, to: "/inbox" },
];

export function isActive(item: NavItem, pathname: string): boolean {
  if (item.exact) return pathname === item.to;
  const paths = [item.to, ...(item.also ?? [])];
  // Prospect records live under /account-sourcing/contacts, which mustn't light up Accounts.
  if (item.to === "/accounts" && pathname.startsWith("/account-sourcing/contacts")) return false;
  // Event spend is its own menu item; it mustn't also light up Events.
  if (item.to === "/events" && (pathname === "/events/spend" || pathname.startsWith("/events/spend/"))) return false;
  // Booth capture is its own menu item too.
  if (item.to === "/events" && (pathname === "/events/during" || pathname.startsWith("/events/during/"))) return false;
  return paths.some((path) => pathname === path || pathname.startsWith(`${path}/`));
}

/** Old classic links (search results, notifications, bookmarks) land on the pages that replaced them. */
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

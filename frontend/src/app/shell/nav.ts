import { Share2, GraduationCap, BriefcaseBusiness, Building2, Calculator, CalendarDays, CalendarPlus, CalendarRange, ChartColumnBig, CheckSquare, Gauge, Database, Handshake, Inbox, KanbanSquare, ListChecks, Megaphone, Radar, Repeat, Sun, Target, UserPlus, Users, type LucideIcon, ClipboardCheck, CalendarCheck, History, ShieldCheck, BadgeCheck, Coins } from "lucide-react";

import { APPROVALS_CAPABILITIES } from "@/shared/session/roles";
import type { Workspace } from "@/shared/session/workspace";
import type { ContentPlanMenu } from "@/shared/api/generated/model";
import type { Hub } from "./hubs";
import { FINANCE_HUB, FINANCE_ICONS, MARKETING_HUBS, NEW_LAYOUT_TOP, newMarketingHubs, tabPath, tabsHere } from "./hubs";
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
  /** A Marketing hub: `also` holds its other tabs, so none of the Sales special cases below apply. */
  hub?: boolean;
  /** A page listed under a group header in the new Marketing layout: its own route, its own menu item, no icon of its own. */
  plain?: boolean;
}

export interface NavGroup {
  label?: string;
  /** The label is a group header with its pages always listed under it (the new Marketing layout). */
  header?: boolean;
  /** Where clicking the header goes (Content opens the Review tab of Pieces); no link when absent. */
  to?: string;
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
      // Approved posts to share from your own profile, with your own tracked link (read-only; Marketing fills it).
      { label: "Share kit", icon: Share2, to: "/share-kit" },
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

/**
 * Marketing's menu (X-12): ten items, each the first tab of a hub (see hubs.ts), then Finance for Finance and admins. Training, Feedback, Ask Zippy, Team and Settings are the
 * sidebar's own bottom rows. An item whose hub has no page in this build is left out, so the menu never links a page that is not there.
 */
const hubItems = (hubs: Hub[]): NavItem[] => hubs.map((hub): NavItem | null => {
  const tabs = tabsHere(hub);
  if (tabs.length === 0) return null;
  return { label: hub.label, icon: hub.icon, to: tabPath(tabs[0].to), also: [...new Set(tabs.slice(1).flatMap((tab) => [tab.to, ...(tab.also ?? [])]).map(tabPath))].filter((path) => path !== tabPath(tabs[0].to)), hub: true, exact: tabs.length === 1 && tabs[0].exact, badge: hub.badge, capability: hub.capability, anyCapability: hub.anyCapability };
}).filter((item): item is NavItem => item !== null);

const FINANCE_GROUP: NavGroup = { label: "Finance", items: FINANCE_HUB.tabs.map((tab) => ({ label: tab.label, icon: FINANCE_ICONS[tab.to], to: tab.to, hub: true, capability: FINANCE_HUB.capability })) };

export const MARKETING_NAV: NavGroup[] = [{ items: hubItems(MARKETING_HUBS) }, FINANCE_GROUP];

/** A group header with its pages always listed under it, each page its own menu item. */
const headerGroup = (hub: Hub): NavGroup | null => {
  const tabs = tabsHere(hub);
  if (tabs.length === 0) return null;
  return { label: hub.label, header: true, items: tabs.map((tab): NavItem => ({ label: tab.label, icon: hub.icon, to: tabPath(tab.to), also: (tab.also ?? []).map(tabPath), hub: true, plain: true, exact: tab.exact, capability: tab.capability, anyCapability: tab.anyCapability })) };
};

/** The page of a header group that the address on screen belongs to: the one whose own address matches it best (Channels is a prefix of Goals' address, so Goals wins there). */
export function activePage(items: NavItem[], pathname: string): NavItem | null {
  const hits = items.filter((item) => isActive(item, pathname));
  return hits.reduce<NavItem | null>((best, item) => (!best || item.to.length > best.to.length ? item : best), null);
}

/** The new Marketing menu (spec section 1): My day, then CONTENT and WORKFLOWS as headers with their pages listed under them, Events and Leads, the previous menu under its own heading, then Finance. A group appears only when one of its pages exists and the person may open it. */
export const newMarketingNav = (menu: ContentPlanMenu): NavGroup[] => {
  const hubs = newMarketingHubs(menu);
  const hub = (key: string) => hubs.filter((h) => h.key === key);
  return [
    { items: hubItems(hub("my-day")) },
    ...hub("content").map(headerGroup).filter((g): g is NavGroup => g !== null).map((g) => (g.items.some((item) => item.to === "/marketing/pieces") ? { ...g, to: "/marketing/pieces?tab=review" } : g)), // clicking Content lands on the work waiting on me
    ...hub("demand-gen").map(headerGroup).filter((g): g is NavGroup => g !== null),
    ...hub("workflows").map(headerGroup).filter((g): g is NavGroup => g !== null),
    ...hub("organic").map(headerGroup).filter((g): g is NavGroup => g !== null),
    { items: hubItems([...hub("events"), ...hub("leads")]) },
    { label: "Previous menu", items: hubItems(hubs.filter((h) => !NEW_LAYOUT_TOP.includes(h.key))) },
    FINANCE_GROUP,
  ];
};

/** The menu of every workspace in the registry. */
const WORKSPACE_NAV: Record<Workspace, NavGroup[]> = { sales: NAV, partner: PARTNER_NAV, marketing: MARKETING_NAV };

// Partner pages are only for the partnerships team (spec 46.1), so Sales never lists one.
const PARTNER_ONLY = new Set(["/partner-sourcing"]);

/** The sidebar as this person sees it in a workspace: items they may open, and no group left empty. */
export function navFor(can: (capability: string) => boolean, workspace: Workspace = "sales", role?: string, menu?: ContentPlanMenu | null): NavGroup[] {
  // Marketing people look at Sales' pipeline, accounts and prospects and nothing else of it (Rakesh, 16 Nov).
  if (workspace === "sales" && isMarketingRole(role)) return marketingSalesMenu(NAV);
  const groups = workspace === "marketing" && menu?.new_menu ? newMarketingNav(menu) : workspace !== "sales" ? WORKSPACE_NAV[workspace] : NAV.map((group) => ({ ...group, items: group.items.filter((item) => !PARTNER_ONLY.has(item.to)) }));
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
  if (item.hub) return [item.to, ...(item.also ?? [])].some((path) => pathname === path || pathname.startsWith(`${path}/`));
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

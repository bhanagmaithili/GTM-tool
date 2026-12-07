import { CalendarDays, CalendarRange, Coins, FileText, Gauge, HeartHandshake, Megaphone, SearchCheck, SlidersHorizontal, Sun, Target, Workflow, Table2, BadgeCheck, ScanLine, type LucideIcon } from "lucide-react";

import type { ContentPlanMenu } from "@/shared/api/generated/model";
import { APPROVALS_CAPABILITIES } from "@/shared/session/roles";

/**
 * The Marketing menu (X-12): ten items, each a "hub" of pages that already have their own routes. A hub's tabs are links to those routes, so no URL
 * changes and no old link needs a redirect. A tab for a page that ships later lists the page's file in `page`, and is shown only while that file is in
 * the build: the stack that adds the page makes its tab appear, and nobody edits the menu. A test checks that every route here has a <Route>.
 */
export interface HubTab {
  label: string;
  to: string;
  /** Other paths that light this tab (its records). */
  also?: string[];
  /** The page's file under src/features/marketing, for a page that is not on main yet: the tab is hidden while it is missing. */
  page?: string;
  capability?: string;
  anyCapability?: string[];
  /** Lit only on its own path. */
  exact?: boolean;
  /** Shown only to leaders (marketing head and admins): the same rule as the My day Team tab. */
  leader?: boolean;
}

export interface Hub {
  key: string;
  label: string;
  icon: LucideIcon;
  tabs: HubTab[];
  /** Who sees the item at all. */
  capability?: string;
  anyCapability?: string[];
  badge?: "due" | "review";
}

// The marketing pages in this build. Only the keys are read: the files are already lazy routes, so this adds no code to the page.
const PAGE_FILES = Object.keys(import.meta.glob("/src/features/marketing/**/*Page.tsx"));
export const pageExists = (page: string | undefined): boolean => !page || PAGE_FILES.some((file) => file.endsWith(`/features/marketing/${page}.tsx`));

export const MARKETING_HUBS: Hub[] = [
  {
    key: "my-day",
    label: "My day",
    icon: Sun,
    // One page, four views in the URL (?tab=). The old Tasks page redirects here (/marketing/tasks), so it has no tab of its own.
    tabs: [
      { label: "My day", to: "/marketing/my-day" },
      { label: "Upcoming", to: "/marketing/my-day?tab=upcoming" },
      { label: "Done", to: "/marketing/my-day?tab=done" },
      { label: "Team", to: "/marketing/my-day?tab=team", leader: true },
    ],
  },
  {
    key: "plan",
    label: "Plan",
    icon: CalendarDays,
    tabs: [
      { label: "Account pages", to: "/marketing/account-pages", page: "accountpages/AccountPagesPage" },
      { label: "Backlog", to: "/marketing/backlog", page: "backlog/BacklogPage" },
      { label: "Calendar", to: "/marketing/calendar" },
      { label: "Campaigns", to: "/marketing/campaigns", page: "campaigns/CampaignsPage" },
      { label: "Competitor claims", to: "/marketing/competitor-claims", page: "claims/ClaimsPage" },
      { label: "Directories", to: "/marketing/directories", page: "directories/DirectoriesPage" },
      { label: "PE operating partners", to: "/marketing/pe-partners", page: "pepartners/PePartnersPage" },
      { label: "Press targets", to: "/marketing/press-targets", page: "press/PressTargetsPage" },
      { label: "Share kit", to: "/marketing/share-kit", page: "sharekit/ShareKitPage" },
    ],
  },
  // Content > Plan and Research (Phase 1 track D): marketing admins only for now; the named planner and researcher open their page by its address until the menu can show it to a named person (the server decides who may use it).
  { key: "content", label: "Content", icon: FileText, capability: "marketing_admin", tabs: [
    { label: "Plan", to: "/marketing/content/plan", page: "contentplan/PlanPage" },
    { label: "Research", to: "/marketing/content/research", page: "contentplan/ResearchPage" },
  ] },
  {
    key: "leads",
    label: "Leads",
    icon: Megaphone,
    tabs: [
      { label: "Inbox", to: "/marketing/inbound" },
      { label: "Replies", to: "/marketing/replies", also: ["/marketing/newsletter", "/marketing/newsletter-replies"] },
      { label: "Community", to: "/marketing/community" },
    ],
  },
  {
    key: "events",
    label: "Events",
    icon: CalendarRange,
    tabs: [
      { label: "Events", to: "/events", also: ["/marketing/events"] },
      { label: "Approvals", to: "/approvals", anyCapability: APPROVALS_CAPABILITIES },
      { label: "Spend", to: "/events/spend", anyCapability: APPROVALS_CAPABILITIES },
      { label: "Booth capture", to: "/events/during", capability: "work_event_leads" },
    ],
  },
  { key: "abm", label: "ABM", icon: Table2, tabs: [{ label: "Tier 1", to: "/marketing/tier1-report" }] },
  {
    key: "customers",
    label: "Customers & advocacy",
    icon: HeartHandshake,
    tabs: [
      { label: "Approved facts", to: "/marketing/approved-facts" },
      { label: "Permissions", to: "/marketing/permissions" },
      { label: "Advocacy asks", to: "/marketing/advocacy-asks" },
      { label: "Reference pool", to: "/marketing/reference", page: "advocacy/reference/ReferencePoolPage" },
      { label: "Expansion", to: "/marketing/expansion" },
    ],
  },
  { key: "control", label: "Control panel", icon: SlidersHorizontal, capability: "marketing_admin", tabs: [{ label: "Control panel", to: "/marketing/control" }, { label: "Channel review", to: "/marketing/review", page: "channelreview/ChannelReviewPage", capability: "marketing_admin" }] },
  // Workflows (Phase 1, T1): the channel registry and setup. Marketing admins only: Raghav by name and the CEO; the item is not listed for anyone else.
  { key: "workflows", label: "Workflows", icon: Workflow, capability: "marketing_admin", tabs: [{ label: "Overview", to: "/marketing/workflows/overview", page: "demandoverview/OverviewPage" }, { label: "Campaigns and spend", to: "/marketing/workflows/campaigns-and-spend", page: "demandoverview/CampaignsSpendPage" }, { label: "Channels", to: "/marketing/workflows" }, { label: "Goals", to: "/marketing/workflows/goals", page: "goals/GoalsPage" }, { label: "Connections", to: "/marketing/workflows/connections", page: "connections/ConnectionsPage" }, { label: "Data health", to: "/marketing/workflows/data-health", page: "datahealth/DataHealthPage" }, { label: "Lead scoring", to: "/marketing/workflows/lead-scoring", page: "leadscoring/LeadScoringPage" }, { label: "Budget", to: "/marketing/workflows/budget", page: "budget/BudgetPage" }, { label: "Send to platforms", to: "/marketing/workflows/send-to-platforms", page: "platformsends/SendPage" }] },
  { key: "funnel", label: "Funnel & pipeline", icon: Gauge, tabs: [{ label: "Funnel & pipeline", to: "/marketing", exact: true }] },
];

/**
 * The new Marketing menu (spec section 1), for everyone who has the Marketing menu (the server's answer says which Content pages and whether Workflows each person may open): My day; Content = Plan, Research, Pieces, Publish; Workflows = Channels, Goals, Connections; Events; Leads.
 * It reuses the hubs above, so no route changes and no old page is retired. Only pages that exist today are listed (Pieces joins when its list page does); the server's answer (`menu`) says which
 * Content pages and whether Workflows this person sees. The stand-alone old Content and Workflows hubs are replaced here and nowhere else; every other old hub stays below the new groups, so no one's daily work leaves the menu.
 */
export function newMarketingHubs(menu: ContentPlanMenu): Hub[] {
  const old = (key: string) => MARKETING_HUBS.find((hub) => hub.key === key) as Hub;
  const content = [
    { key: "pieces", tab: { label: "Review and publish", to: "/marketing/pieces", page: "pieces/PiecesPage" } },  // first: where the work waits; Publish is a tab of it, not a menu item
    { key: "plan", tab: { label: "Plan", to: "/marketing/content/plan", page: "contentplan/PlanPage" } },  // second: its own page (a different person plans than researches)
    { key: "research", tab: { label: "Research", to: "/marketing/content/research", page: "contentplan/ResearchPage" } },  // third
  ].filter((entry) => (entry.key === "pieces" ? menu.content.some((key) => key === "plan" || key === "research" || key === "publish") : menu.content.some((key) => key === entry.key))).map((entry) => entry.tab);
  const workflows = { ...old("workflows"), capability: undefined, tabs: old("workflows").tabs.filter((tab) => !DEMAND_GEN_PAGES[tab.to]) };  // Channels, Goals and Connections stay Workflows; the Demand gen pages move to their own group
  const demandGen = { key: "demand-gen", label: "Demand gen", icon: Target, tabs: Object.keys(DEMAND_GEN_PAGES).map((to) => old("workflows").tabs.find((tab) => tab.to === to)).filter((tab): tab is HubTab => !!tab && (menu.demand_gen ?? []).includes(DEMAND_GEN_PAGES[tab.to])).map((tab) => (tab.to.endsWith("/budget") ? { ...tab, label: "Budget and approvals" } : tab)) };  // the server says which of them this person sees
  const organic = { key: "organic", label: "Organic and AEO", icon: SearchCheck, tabs: [{ label: "AI answers", to: "/marketing/organic/ai-answers", page: "organic/AiAnswersPage" }, { label: "Site audit", to: "/marketing/organic/site-audit", page: "organic/SiteAuditPage" }] };  // everyone with the Marketing menu; the buttons follow the API's 409/403
  return [
    old("my-day"),
    ...(content.length ? [{ key: "content", label: "Content", icon: FileText, tabs: content }] : []),
    ...(demandGen.tabs.length ? [demandGen] : []),
    ...(menu.workflows ? [workflows] : []),
    organic,
    old("events"),
    old("leads"),
    // Everything else stays below under "Previous menu", untouched (same keys and gates), until the cutover drops it. The old Plan hub is renamed so two items are not both called Plan.
    ...MARKETING_HUBS.filter((hub) => !NEW_LAYOUT_TOP.includes(hub.key)).map((hub) => (hub.key === "plan" ? { ...hub, label: "Plan (previous)" } : hub)),
  ];
}

/** The hubs the new layout shows on top. Content and Workflows are expandable parents in the side menu (their pages are menu items, not tabs inside the pages); the rest of the list is the previous menu. */
export const NEW_LAYOUT_TOP: string[] = ["my-day", "content", "demand-gen", "workflows", "organic", "events", "leads"];
export const NEW_LAYOUT_PARENTS: string[] = ["content", "demand-gen", "workflows", "organic"];

/** The Workflows tabs that belong to Demand gen, and the name the server's menu answer uses for each. */
const DEMAND_GEN_PAGES: Record<string, string> = {
  "/marketing/workflows/overview": "overview",
  "/marketing/workflows/campaigns-and-spend": "campaigns",
  "/marketing/workflows/lead-scoring": "lead_scoring",
  "/marketing/workflows/send-to-platforms": "send",
  "/marketing/workflows/budget": "budget",
  "/marketing/workflows/data-health": "data_health",
};

/** The Finance group: Finance and admins (the Finance role's own menu is FINANCE_NAV and is untouched). */
export const FINANCE_HUB: Hub = {
  key: "finance",
  label: "Finance",
  icon: BadgeCheck,
  capability: "view_event_finance",
  tabs: [
    { label: "Approvals", to: "/approvals" },
    { label: "Event spend", to: "/events/spend" },
  ],
};
export const FINANCE_ICONS: Record<string, LucideIcon> = { "/approvals": BadgeCheck, "/events/spend": Coins, "/events/during": ScanLine };

/** A tab's path without its ?query. */
export const tabPath = (to: string): string => to.split("?")[0];
const tabValue = (to: string): string | null => new URLSearchParams(to.split("?")[1] ?? "").get("tab");

/** Is this tab the one on screen? Tabs that share a path (My day's views) are told apart by ?tab=; the one with no value is the default and also catches an unknown value. */
export function tabActive(tab: HubTab, pathname: string, search: string, shown: HubTab[]): boolean {
  const matches = [tab.to, ...(tab.also ?? [])].map(tabPath).some((path) => (tab.exact ? pathname === path : pathname === path || pathname.startsWith(`${path}/`)));
  if (!matches) return false;
  const current = new URLSearchParams(search).get("tab");
  const own = tabValue(tab.to);
  if (own) return current === own;
  const siblings = shown.filter((other) => other !== tab && tabPath(other.to) === tabPath(tab.to) && tabValue(other.to));
  return siblings.length === 0 || !siblings.some((other) => tabValue(other.to) === current);
}

/** The tabs of a hub this build has. A feed tab is kept here and hidden by the strip once it knows the feed is empty. */
export const tabsHere = (hub: Hub): HubTab[] => hub.tabs.filter((tab) => pageExists(tab.page));

/** The hub a path belongs to, for the tab strip; the longest matching tab path wins. null when it belongs to none or to a hub with a single tab. */
export function hubFor(pathname: string, hubs: Hub[] = MARKETING_HUBS): Hub | null {
  let best: { hub: Hub; length: number } | null = null;
  for (const hub of hubs) {
    for (const tab of tabsHere(hub)) {
      for (const path of [tab.to, ...(tab.also ?? [])].map(tabPath)) {
        const matches = tab.exact ? pathname === path : pathname === path || pathname.startsWith(`${path}/`);
        if (matches && (!best || path.length > best.length)) best = { hub, length: path.length };
      }
    }
  }
  return best && tabsHere(best.hub).length > 1 ? best.hub : null;
}

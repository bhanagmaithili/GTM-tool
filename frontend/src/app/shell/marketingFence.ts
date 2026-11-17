import type { NavGroup } from "./nav";

/** The roles whose home is Marketing: they look at Sales and Partnerships, they don't work in them (Rakesh, decision 2 of 15 Nov). */
export const MARKETING_ROLES: readonly string[] = ["marketing", "marketing_head"];
export const isMarketingRole = (role: string | undefined): boolean => Boolean(role && MARKETING_ROLES.includes(role));

/** The only Sales pages a marketing person gets (an allow-list: a new Sales item stays hidden from them): accounts and prospects to look at, the two marketing pages and the Tools (Data room, Pricing). */
export const MARKETING_SALES_VIEW: readonly string[] = ["/accounts", "/prospects", "/marketing-inbound", "/marketing-dashboard", "/data-room", "/pricing"];

export function marketingSalesMenu(groups: NavGroup[]): NavGroup[] {
  return groups.map((group) => ({ ...group, items: group.items.filter((item) => MARKETING_SALES_VIEW.includes(item.to)) })).filter((group) => group.items.length > 0);
}

// Pages open to them by path: the read-only views and the pages every workspace shares. /approvals is the event approvals page (Events' Approvals tab): the server lets only view_event_finance, manage_events and manage_sourcing read it, the tab shows to the same three.
const OPEN = ["/marketing", "/marketing-inbound", "/marketing-dashboard", "/data-room", "/pricing", "/accounts", "/account-sourcing", "/companies", "/prospects", "/contacts", "/events", "/approvals", "/training", "/content-approval", "/settings", "/inbox", "/feedback", "/partners"];
// The Sales pages that have a Marketing version, which is where they go instead.
const MOVED: Record<string, string> = { "/my-day": "/marketing/my-day", "/tasks": "/marketing/my-day" };
const under = (pathname: string, root: string) => pathname === root || pathname.startsWith(`${root}/`);

/** Where a marketing person is sent instead of a Sales page that isn't theirs, or null when the page is open to them. */
export function marketingRedirect(pathname: string): string | null {
  if (pathname === "/" || OPEN.some((root) => under(pathname, root))) return null;
  const moved = Object.keys(MOVED).find((root) => under(pathname, root));
  return moved ? MOVED[moved] : "/marketing";
}

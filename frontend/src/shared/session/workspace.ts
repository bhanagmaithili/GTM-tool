import { useSyncExternalStore } from "react";
import { useLocation } from "react-router-dom";

/**
 * Sales or Partnerships (spec 46). A page under /partners/ works in Partnerships: every API call it makes says so in
 * the X-Workspace header, and the server answers with partner rows only (or 403 for someone not on the partnerships
 * team). The partner pages are the sales pages at a /partners/ path, so the same screens serve both.
 */
export type Workspace = "sales" | "partner";

export const WORKSPACE_HEADER = "X-Workspace";
export const PARTNER_ROOT = "/partners";
/** Sales pages that have a Partnerships version at /partners<path>. More join as each part is built. */
export const MIRRORED: readonly string[] = ["/deals", "/prospects", "/review-send", "/sequences", "/day-review", "/my-day", "/meetings", "/tasks", "/data-room", "/pricing"];
/** Partnerships pages that live outside /partners/ (spec 46.6 keeps Partner sourcing where it is). */
const PARTNER_PAGES: readonly string[] = ["/partner-sourcing"];
/** Sales pages with no Partnerships version yet: opening one is working in Sales. */
const SALES_ONLY: readonly string[] = [
  "/pipeline", "/pre-meeting-assistance", "/accounts", "/sales-sourcing",
  "/marketing-inbound", "/marketing-dashboard", "/sales-analytics", "/sales-review", "/ownership-health", "/plan",
];
// The switcher's last choice. The server reads it to decide where someone opens next time (spec 46.3).
export const LAST_WORKSPACE = "workspace.last";
export const HOME: Record<Workspace, string> = { sales: "/my-day", partner: "/partners/my-day" };

const under = (pathname: string, root: string) => pathname === root || pathname.startsWith(`${root}/`);

/** The workspace a path belongs to, or null for pages both share (Settings, Training, Inbox). */
export function workspaceOfPath(pathname: string): Workspace | null {
  if (under(pathname, PARTNER_ROOT) || PARTNER_PAGES.some((root) => under(pathname, root))) return "partner";
  return [...MIRRORED, ...SALES_ONLY].some((root) => under(pathname, root)) ? "sales" : null;
}

/** A sales page with a Partnerships version, which the route itself sends to the right workspace. */
export function isMirrored(pathname: string): boolean {
  return MIRRORED.some((root) => under(pathname, root));
}

// Who's signed in and what they may do is the same in both workspaces, and it's what tells a /partners/ page whether to
// send someone back to Sales, so it never asks for Partnerships.
const SHARED_ENDPOINTS: readonly string[] = ["/api/v2/me"];
// The bell, Inbox, Zippy, the search and the sidebar's My day, Review & send and deal counts sit on pages both workspaces share (/inbox, Settings, Training), so their calls follow the workspace someone is working in.
// Without the counts here, a partner user on Settings saw the Sales numbers beside Partnerships' menu (audit A8, 14 Nov).
const FOLLOW_WORKING_IN: readonly string[] = ["/api/v2/inbox", "/api/v2/assistant", "/api/v1/search", "/api/v2/my-day/count", "/api/v2/outreach/review/count", "/api/v2/deal-cycle/review/count"];

/** What an API call made from the page on screen says it works in: only /partners/ pages ask for Partnerships. */
export function requestWorkspace(url?: string): Workspace {
  if (url && SHARED_ENDPOINTS.some((root) => under(url.split("?")[0], root))) return "sales";
  if (url && FOLLOW_WORKING_IN.some((root) => under(url.split("?")[0], root))) return current ?? home ?? "sales";
  return typeof window !== "undefined" && under(window.location.pathname, PARTNER_ROOT) ? "partner" : "sales";
}

/** The same page in the other workspace, e.g. /deals/1 and /partners/deals/1. A path with no partner version stays as it is. */
export function pathIn(workspace: Workspace, path: string): string {
  if (workspace === "partner") return MIRRORED.some((root) => under(path.split(/[?#]/)[0], root)) ? `${PARTNER_ROOT}${path}` : path;
  return under(path, PARTNER_ROOT) ? path.slice(PARTNER_ROOT.length) || "/" : path;
}

/**
 * The workspace someone is working in: the last workspace page they opened in this tab. A shared page (Settings) keeps
 * it, so the sidebar and links stay in Partnerships there. A fresh tab starts from the page it opens, else from where
 * the person opens (their remembered choice).
 */
let current: Workspace | null = null;
const listeners = new Set<() => void>();

/** Where the person opens when no workspace page has been opened yet in this tab (their remembered choice), so a fresh /inbox agrees with the menu. */
let home: Workspace | null = null;

export function setHomeWorkspace(next: Workspace) {
  home = next;
}

export function setWorkingIn(next: Workspace) {
  if (current === next) return;
  current = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function workingIn(): Workspace | null {
  return current;
}

export function useWorkingIn(home: Workspace): Workspace {
  return useSyncExternalStore(subscribe, () => current, () => null) ?? home;
}

/** The workspace of the page on screen, from its path: what a mirrored page shows itself as. */
export function usePageWorkspace(): Workspace {
  return workspaceOfPath(useLocation().pathname) === "partner" ? "partner" : "sales";
}

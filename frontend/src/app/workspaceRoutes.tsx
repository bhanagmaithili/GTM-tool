import { useLayoutEffect, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { useMe } from "@/shared/session/me";
import { HubTabs } from "./shell/HubTabs";
import { HOME, WORKSPACES, asWorkspace, pathIn, setWorkingIn, useWorkingIn, workingIn, type Workspace } from "@/shared/session/workspace";

/** Says which workspace the page on screen is in, so the sidebar and shared pages follow it. */
function InWorkspace({ workspace, children }: { workspace: Workspace; children: ReactNode }) {
  useLayoutEffect(() => setWorkingIn(workspace), [workspace]);
  return <>{children}</>;
}

/**
 * A sales page with a version in another workspace (spec 46.2). Every link in the app is written for Sales (/deals/1), so
 * one followed from inside Partnerships opens the partner version (/partners/deals/1). A fresh tab, the switcher, or a
 * link that says it means Sales (state `{ workspace: "sales" }`) opens Sales.
 */
export function SalesPage({ children }: { children: ReactNode }) {
  const location = useLocation();
  const { data: me } = useMe();
  const meant = (location.state as { workspace?: Workspace } | null)?.workspace;
  const working = workingIn();
  if (working && working !== "sales" && meant !== "sales" && me?.workspaces?.includes(working)) {
    const here = `${location.pathname}${location.search}${location.hash}`;
    const there = pathIn(working, here);
    if (there !== here) return <Navigate to={there} replace state={location.state} />;
  }
  return <InWorkspace workspace="sales">{children}</InWorkspace>;
}

/** A page of another workspace: only people it is offered to open one (spec 46.1); anyone else lands on the sales version, or My day. */
export function WorkspacePage({ workspace, children }: { workspace: Workspace; children: ReactNode }) {
  const location = useLocation();
  const { data: me } = useMe();
  if (!me) return null;
  if (!me.workspaces?.includes(workspace)) {
    // Only a workspace that mirrors Sales pages has a Sales version of its path; Marketing's own pages (/marketing/inbound) have none, so they land on My day.
    const sales = WORKSPACES[workspace].mirrored.length ? pathIn("sales", `${location.pathname}${location.search}`) : `${location.pathname}${location.search}`;
    return <Navigate to={sales === `${location.pathname}${location.search}` ? HOME.sales : sales} replace />;
  }
  return (
    <InWorkspace workspace={workspace}>
      {workspace === "marketing" ? <HubTabs /> : null}
      {children}
    </InWorkspace>
  );
}

/** A page both Sales and Marketing open (Events, Approvals, Event spend): in Marketing it carries its hub's tab strip, in Sales it is unchanged. */
export function SharedHubPage({ children }: { children: ReactNode }) {
  const { data: me } = useMe();
  // The same answer the sidebar gives, so a page opened fresh (a bookmark) shows the strip beside the Marketing menu.
  const workspace = useWorkingIn(asWorkspace(me?.home_workspace));
  return (
    <>
      {workspace === "marketing" ? <HubTabs /> : null}
      {children}
    </>
  );
}

/** A Partnerships page. */
export function PartnerPage({ children }: { children: ReactNode }) {
  return <WorkspacePage workspace="partner">{children}</WorkspacePage>;
}

/** The app's front door: where this person opens (spec 46.3). */
export function HomeRedirect() {
  const { data: me } = useMe();
  if (!me) return null;
  return <Navigate to={HOME[asWorkspace(me.home_workspace)]} replace />;
}

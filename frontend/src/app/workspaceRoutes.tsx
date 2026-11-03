import { useLayoutEffect, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { useMe } from "@/shared/session/me";
import { HOME, pathIn, setWorkingIn, workingIn, type Workspace } from "@/shared/session/workspace";

/** Says which workspace the page on screen is in, so the sidebar and shared pages follow it. */
function InWorkspace({ workspace, children }: { workspace: Workspace; children: ReactNode }) {
  useLayoutEffect(() => setWorkingIn(workspace), [workspace]);
  return <>{children}</>;
}

/**
 * A sales page with a Partnerships version (spec 46.2). Every link in the app is written for Sales (/deals/1), so one
 * followed from inside Partnerships opens the partner version (/partners/deals/1). A fresh tab, the switcher, or a link
 * that says it means Sales (state `{ workspace: "sales" }`) opens Sales.
 */
export function SalesPage({ children }: { children: ReactNode }) {
  const location = useLocation();
  const { data: me } = useMe();
  const meant = (location.state as { workspace?: Workspace } | null)?.workspace;
  if (workingIn() === "partner" && meant !== "sales" && me?.workspaces?.includes("partner")) {
    return <Navigate to={pathIn("partner", `${location.pathname}${location.search}${location.hash}`)} replace state={location.state} />;
  }
  return <InWorkspace workspace="sales">{children}</InWorkspace>;
}

/** A Partnerships page: only the partnerships team opens one (spec 46.1); anyone else lands on the sales version, or My day. */
export function PartnerPage({ children }: { children: ReactNode }) {
  const location = useLocation();
  const { data: me } = useMe();
  if (!me) return null;
  if (!me.workspaces?.includes("partner")) {
    const sales = pathIn("sales", `${location.pathname}${location.search}`);
    return <Navigate to={sales === `${location.pathname}${location.search}` ? HOME.sales : sales} replace />;
  }
  return <InWorkspace workspace="partner">{children}</InWorkspace>;
}

/** The app's front door: where this person opens (spec 46.3). */
export function HomeRedirect() {
  const { data: me } = useMe();
  if (!me) return null;
  return <Navigate to={HOME[me.home_workspace === "partner" ? "partner" : "sales"]} replace />;
}

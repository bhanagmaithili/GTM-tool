import { lazy } from "react";

import { useAuth } from "@/shared/session/auth";
import { isFinanceRole } from "@/shared/session/roles";

const AppShell = lazy(() => import("./AppShell"));
const FinanceShell = lazy(() => import("./FinanceShell"));

/** The frame around every signed-in page. A Finance account gets its own small one (the Approvals page and nothing else); everyone else the full app. The server refuses Finance every other route; this is the page side of that. */
export function RoleShell() {
  const { user } = useAuth();
  return isFinanceRole(user?.role) ? <FinanceShell /> : <AppShell />;
}

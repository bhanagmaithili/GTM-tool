import { LogOut } from "lucide-react";
import { Suspense } from "react";
import { Navigate, NavLink, Outlet, useLocation } from "react-router-dom";

import { PageLoading } from "@/app/BootScreen";
import { cn } from "@/shared/lib/cn";
import { Button } from "@/shared/ui";
import { useAuth } from "@/shared/session/auth";
import { roleLabel } from "@/shared/session/roles";
import { useTheme } from "@/shared/session/theme";
import { AccountMenu } from "./AccountMenu";
import { BeaconWordmark } from "./BeaconWordmark";
import { FINANCE_NAV } from "./nav";
import { ViewAsChip } from "./ViewAs";

/**
 * The frame a Finance account gets: its two menu items, Approvals and Event spend, and the account menu. Every other address lands on /approvals; a single request (/approvals/:id, where an email's link opens) stays inside the frame.
 * Hiding the rest is only tidiness: the server refuses Finance everything but the approval pages (gtm/platform/finance_access.py),
 * which is also why this frame makes none of the requests the full app's frame does (search, alerts, Zippy, counts).
 */
export default function FinanceShell() {
  const { pathname } = useLocation();
  useTheme();
  const { user, logout } = useAuth();
  const name = user?.name ?? user?.email ?? "You";
  if (pathname !== "/approvals" && pathname !== "/events/spend" && !/^\/approvals\/[^/]+\/?$/.test(pathname)) return <Navigate to="/approvals" replace />;
  const items = FINANCE_NAV.flatMap((group) => group.items);
  return (
    <div className="flex h-dvh w-full flex-col overflow-hidden md:flex-row" data-workspace="sales">
      <aside className="theme-sidebar flex shrink-0 flex-wrap items-center gap-x-2 border-b border-line bg-sidebar px-3 font-ui text-sm text-fg md:h-full md:w-60 md:flex-col md:flex-nowrap md:items-stretch md:gap-x-0 md:border-b-0 md:border-r md:px-0">
        <div className="flex h-12 shrink-0 items-center md:px-3">
          <BeaconWordmark className="px-1" />
        </div>
        {/* Narrow screens: who is signed in and the way out sit in the top row; the menu below is two full-width tabs. */}
        <div className="ml-auto flex min-w-0 flex-1 items-center justify-end gap-2 md:hidden" data-testid="finance-account-chip">
          <span className="min-w-0 text-right leading-tight">
            <span className="block text-xs font-medium break-words text-fg">{name}</span>
            <span className="block text-2xs text-fg-muted uppercase">{roleLabel(user?.role)}</span>
          </span>
          <Button size="sm" variant="secondary" onClick={logout} aria-label="Sign out"><LogOut />Sign out</Button>
        </div>
        <nav aria-label="Main" className="flex w-full gap-1 pb-2 md:flex-1 md:flex-col md:gap-px md:px-3 md:pb-3">
          {items.map((item) => {
            // A single request (/approvals/:id) belongs to Approvals.
            const here = item.to === "/approvals" ? pathname === "/approvals" || pathname.startsWith("/approvals/") : pathname === item.to;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                aria-current={here ? "page" : undefined}
                className={cn("flex min-h-9 flex-1 items-center justify-center gap-2 rounded-md border border-transparent px-2 py-1 text-center text-sm text-fg-muted hover:bg-surface hover:text-fg md:h-7 md:min-h-0 md:w-full md:flex-none md:justify-start md:text-left", here && "border-accent bg-surface font-semibold text-accent shadow-[0_1px_2px_rgb(0_40_25/0.12)] hover:text-accent md:border-transparent md:shadow-[0_1px_2px_rgb(0_40_25/0.12),inset_3px_0_0_var(--ui-accent)]")}
              >
                <item.icon className={cn("size-4 shrink-0", here && "text-accent")} />
                <span className="min-w-0 text-left break-words">{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
        <div className="hidden border-t border-line p-3 md:block">
          <AccountMenu />
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <main className="relative flex min-h-0 flex-1 flex-col">
          {/* An admin viewing as Finance needs the way back. */}
          <ViewAsChip />
          <div className="min-h-0 flex-1 overflow-y-auto">
            <Suspense fallback={<PageLoading />}>
              <Outlet />
            </Suspense>
          </div>
        </main>
      </div>
    </div>
  );
}

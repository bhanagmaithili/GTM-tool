import { Suspense } from "react";
import { Navigate, NavLink, Outlet, useLocation } from "react-router-dom";

import { PageLoading } from "@/app/BootScreen";
import { cn } from "@/shared/lib/cn";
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
  if (pathname !== "/approvals" && pathname !== "/events/spend" && !/^\/approvals\/[^/]+\/?$/.test(pathname)) return <Navigate to="/approvals" replace />;
  const items = FINANCE_NAV.flatMap((group) => group.items);
  return (
    <div className="flex h-dvh w-full flex-col overflow-hidden md:flex-row" data-workspace="sales">
      <aside className="theme-sidebar flex shrink-0 flex-col border-b border-line bg-sidebar font-ui text-sm text-fg md:h-full md:w-60 md:border-b-0 md:border-r">
        <div className="flex h-12 items-center px-3">
          <BeaconWordmark className="flex-1 px-1" />
        </div>
        <nav aria-label="Main" className="flex gap-px px-3 pb-3 md:flex-1 md:flex-col">
          {items.map((item) => {
            // A single request (/approvals/:id) belongs to Approvals.
            const here = item.to === "/approvals" ? pathname === "/approvals" || pathname.startsWith("/approvals/") : pathname === item.to;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                aria-current={here ? "page" : undefined}
                className={cn("flex h-7 w-full items-center gap-2 rounded-md px-2 text-sm text-fg-muted hover:bg-surface hover:text-fg", here && "bg-surface font-semibold text-accent shadow-[0_1px_2px_rgb(0_40_25/0.12),inset_3px_0_0_var(--ui-accent)] hover:text-accent")}
              >
                <item.icon className={cn("size-4 shrink-0", here && "text-accent")} />
                <span className="min-w-0 flex-1 truncate text-left">{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
        <div className="border-t border-line p-3">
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

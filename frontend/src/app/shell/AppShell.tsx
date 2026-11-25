import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Menu as MenuIcon, MessageSquarePlus, Search } from "lucide-react";
import { Suspense, useEffect, useRef, useState } from "react";
import { isMarketingRole, marketingRedirect } from "./marketingFence";
import { Navigate, Outlet, useLocation, useNavigationType } from "react-router-dom";

import { PageLoading } from "@/app/BootScreen";
import { useFeatureUse } from "@/shared/lib/featureUse";
import { usePresenceHeartbeat } from "@/shared/session/presence";
import { useMe } from "@/shared/session/me";
import { asWorkspace, useWorkingIn } from "@/shared/session/workspace";
import { useTheme } from "@/shared/session/theme";
import { Button } from "@/shared/ui";
import { BeaconWordmark } from "./BeaconWordmark";
import { CommandPalette } from "./CommandPalette";
import { GiveFeedbackDialog } from "@/features/feedback/GiveFeedbackDialog";
import { ZippyDock } from "@/features/zippy/ZippyPanel";
import { AircallDock } from "@/features/calls/dock/AircallDock";
import { ReachProvider } from "@/features/reach/ReachProvider";
import { ZippyProvider } from "@/features/zippy/ZippyProvider";
import { Notifications } from "./Notifications";
import { QuickCreate } from "./QuickCreate";
import { Sidebar } from "./Sidebar";
import { ViewAsChip } from "./ViewAs";
import { FaqCheckPopup } from "@/features/faqcheck/FaqCheckPopup";
import { PageHelp, TrainingBanner, WhatsNew } from "@/features/training/TrainingPrompts";
import { TrainingProvider } from "@/features/training/TrainingProvider";

// Same key as the classic sidebar, so the choice carries across shells.
const COLLAPSED_KEY = "crm.sidebar.collapsed";

function useCollapsed(): [boolean, () => void] {
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return window.localStorage.getItem(COLLAPSED_KEY) === "1";
    } catch {
      return false;
    }
  });
  const toggle = () =>
    setCollapsed((current) => {
      try {
        window.localStorage.setItem(COLLAPSED_KEY, current ? "0" : "1");
      } catch {
        // Storage can be unavailable; the sidebar still toggles for this visit.
      }
      return !current;
    });
  return [collapsed, toggle];
}

/** The app frame: sidebar, command palette, notifications and account menu around every page. */
export default function AppShell() {
  const { pathname } = useLocation();
  const navigationType = useNavigationType();
  const [collapsed, toggleCollapsed] = useCollapsed();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  useTheme();
  const { data: me } = useMe();
  // Per-workspace accent tokens in theme.css key off this; Sales sets none.
  const workspace = useWorkingIn(asWorkspace(me?.home_workspace));
  useFeatureUse(pathname);
  // A marketing person is sent from a Sales page that isn't theirs to its Marketing version, or to Marketing.
  const fence = me && isMarketingRole(me.role) ? marketingRedirect(pathname) : null;
  usePresenceHeartbeat();

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // A new page starts at the top; back and forward keep their place.
  useEffect(() => {
    if (navigationType === "PUSH") scroller.current?.scrollTo({ top: 0 });
  }, [pathname, navigationType]);

  const openSearch = () => {
    setDrawerOpen(false);
    setPaletteOpen(true);
  };

  const openFeedback = () => {
    setDrawerOpen(false);
    setFeedbackOpen(true);
  };

  return (
    <TrainingProvider>
    <ZippyProvider>
    <ReachProvider>
      <div className="flex h-dvh w-full overflow-hidden" data-workspace={workspace}>
        <aside className="hidden h-full shrink-0 border-r border-line md:block">
          <Sidebar collapsed={collapsed} onToggleCollapsed={toggleCollapsed} onOpenSearch={openSearch} onGiveFeedback={openFeedback} />
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex h-12 shrink-0 items-center gap-1.5 border-b border-line bg-sidebar px-2 font-ui md:hidden">
            <Button variant="ghost" size="icon" aria-label="Open menu" onClick={() => setDrawerOpen(true)}>
              <MenuIcon />
            </Button>
            <BeaconWordmark className="flex-1 px-1" />
            <Button variant="ghost" size="icon" aria-label="Search" onClick={openSearch}>
              <Search />
            </Button>
            <Button variant="ghost" size="icon" aria-label="Give feedback" onClick={openFeedback}>
              <MessageSquarePlus className="text-accent" />
            </Button>
            <PageHelp />
            <Notifications />
            <QuickCreate />
          </header>

          <main className="relative flex min-h-0 flex-1 flex-col">
            {/* Its own row rather than laid over the page, so it never sits on a page's Add or Export. */}
            <ViewAsChip />
            <TrainingBanner />
            <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto">
              <Suspense fallback={<PageLoading />}>
                {fence ? <Navigate to={fence} replace /> : <Outlet />}
              </Suspense>
            </div>
          </main>
        </div>
        <ZippyDock />
      </div>
      <AircallDock sidebarCollapsed={collapsed} />

      <DialogPrimitive.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-[300] bg-ink/25 motion-overlay md:hidden dark:bg-black/55" />
          <DialogPrimitive.Content
            aria-describedby={undefined}
            // Focus the drawer itself, not its first button (which would pop that button's tooltip).
            onOpenAutoFocus={(event) => {
              event.preventDefault();
              (event.currentTarget as HTMLElement | null)?.focus();
            }}
            className="fixed inset-y-0 left-0 z-[301] w-72 max-w-[85vw] border-r border-line shadow-modal motion-drawer focus:outline-none md:hidden"
          >
            <DialogPrimitive.Title className="sr-only">Navigation</DialogPrimitive.Title>
            <Sidebar className="w-full" onOpenSearch={openSearch} onGiveFeedback={openFeedback} onNavigate={() => setDrawerOpen(false)} />
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <GiveFeedbackDialog open={feedbackOpen} onClose={() => setFeedbackOpen(false)} />
      <WhatsNew />
      <FaqCheckPopup />
    </ReachProvider>
    </ZippyProvider>
    </TrainingProvider>
  );
}

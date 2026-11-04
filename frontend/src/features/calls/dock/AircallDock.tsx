import { EyeOff, Minus, Phone, PhoneCall, PhoneOff } from "lucide-react";
import { useEffect, useState } from "react";

import { useMyCalling } from "@/shared/api/generated/calling/calling";
import { cn } from "@/shared/lib/cn";
import { Button, Tooltip, toast } from "@/shared/ui";
import { clock, type CallState } from "./callState";
import { setDockHidden, useDockHidden } from "./dockPref";
import { useAircallWorkspace } from "./useAircallWorkspace";

const CONTAINER = "aircall-dock-workspace";

/**
 * The Aircall phone docked in the CRM (Rakesh, 4 Nov: "same as how it used to be"). Only for a rep whose Aircall user and number
 * an admin has saved, while Aircall is on and connected. Calls start, ring and end here; the Call button sends them in.
 * Bottom left, beside the sidebar: the call screen opens on the right, and the phone must not cover its log or Save call.
 */
export function AircallDock({ sidebarCollapsed }: { sidebarCollapsed: boolean }) {
  const mine = useMyCalling({ query: { retry: false, staleTime: 5 * 60_000 } });
  const hidden = useDockHidden();
  const ready = Boolean(mine.data?.aircall_on && mine.data.connected && mine.data.set_up);
  return ready && !hidden ? <DockPanel left={sidebarCollapsed ? "left-[4.5rem]" : "left-64"} /> : null;
}

function useSeconds(since: number | null): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (since === null) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [since]);
  return since === null ? 0 : (now - since) / 1000;
}

function statusOf(call: CallState, signedIn: boolean, seconds: number): string {
  if (call.status === "answered") return clock(seconds);
  if (call.status === "ringing") return call.incoming ? "Incoming call" : "Ringing…";
  if (call.status === "ended") return "Call ended";
  return signedIn ? "Ready for calls" : "Sign in to Aircall";
}

function DockPanel({ left }: { left: string }) {
  const [open, setOpen] = useState(false);
  const { signedIn, failed, call } = useAircallWorkspace(CONTAINER, () => setOpen(true));
  const status = statusOf(call, signedIn, useSeconds(call.status === "answered" ? call.startedAt : null));
  const Icon = call.status === "answered" ? PhoneCall : call.status === "ended" ? PhoneOff : Phone;
  const live = call.status === "ringing" || call.status === "answered";
  if (failed) return null;

  const hide = () => {
    setDockHidden(true);
    toast.info("Aircall phone hidden", { description: "Bring it back in Settings > Connections. Aircall calls then ring your Aircall app." });
  };
  return (
    <>
      {open ? null : (
        <button
          type="button"
          data-tour="aircall-dock"
          data-over-dialogs
          onClick={() => setOpen(true)}
          className={cn("pointer-events-auto fixed bottom-4 z-[304] flex w-48 items-center gap-2.5 rounded-xl border border-line bg-surface-raised px-3 py-2 text-left shadow-pop transition-transform hover:scale-[1.02] max-md:hidden", left)}
        >
          <span className={cn("relative grid size-8 shrink-0 place-items-center rounded-lg text-white", live ? "bg-success" : "bg-accent")}>
            <Icon aria-hidden className="size-4" />
            {live ? <span aria-hidden className="absolute -top-1 -right-1 size-2.5 animate-pulse rounded-full border-2 border-surface-raised bg-danger" /> : null}
          </span>
          <span className="grid min-w-0">
            <span className="text-sm font-medium text-fg">Aircall</span>
            <span className="truncate text-xs text-fg-muted">{status}</span>
          </span>
        </button>
      )}
      {/* Always in the page, so the workspace never reloads and a call carries on while the panel is closed. */}
      <section
        aria-label="Aircall phone"
        aria-hidden={!open}
        data-tour="aircall-dock-panel"
        data-over-dialogs
        className={cn(
          left,
          // Above a dialog like the call screen, and clickable while it's open (a modal dialog turns pointer events off outside it).
          "pointer-events-auto fixed bottom-4 z-[305] flex h-[min(712px,calc(100dvh-2rem))] w-[378px] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-xl border border-line bg-surface-raised shadow-modal max-md:hidden",
          !open && "!pointer-events-none invisible",
        )}
      >
        <header className="flex shrink-0 items-center gap-2 border-b border-line-subtle px-3 py-2">
          <Icon aria-hidden className={cn("size-4", live ? "text-success" : "text-fg-muted")} />
          <span className="text-sm font-medium text-fg">Aircall</span>
          <span className="truncate text-xs text-fg-muted">{status}</span>
          <span className="ml-auto flex items-center gap-1">
            <Tooltip content="Hide the phone on this browser">
              <Button variant="ghost" size="icon-sm" aria-label="Hide the Aircall phone" onClick={hide}>
                <EyeOff />
              </Button>
            </Tooltip>
            <Button variant="ghost" size="icon-sm" aria-label="Minimise the Aircall phone" onClick={() => setOpen(false)}>
              <Minus />
            </Button>
          </span>
        </header>
        <div id={CONTAINER} className="min-h-0 flex-1" />
      </section>
    </>
  );
}

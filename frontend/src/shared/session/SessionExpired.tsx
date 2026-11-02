import { X } from "lucide-react";

import { cn } from "@/shared/lib/cn";
import { Button } from "@/shared/ui";

/**
 * "Session expired" banner, mounted by the session provider (auth.tsx).
 *
 * No hard redirect to /login on a 401: that threw away whatever the rep had typed. Sign-in opens in a new tab; when
 * the new token lands in localStorage, the provider (storage event) re-checks the session in this tab and switches
 * the banner to "signed in again", so the rep can simply retry what they were doing.
 *
 * It also says when a view-as session has run out, as the page has just gone back to showing the admin's own work.
 */
export function SessionExpired({ status, loginUrl, onDismiss }: { status: "expired" | "resumed" | "view-ended"; loginUrl: string; onDismiss: () => void }) {
  const expired = status === "expired";
  return (
    <div
      role={expired ? "alert" : "status"}
      aria-live={expired ? "assertive" : "polite"}
      // Above drawers, dialogs and the mobile nav.
      className={cn(
        "fixed top-4 left-1/2 z-[2000] flex w-[min(560px,calc(100vw-32px))] -translate-x-1/2 items-start gap-3 rounded-xl border bg-surface p-3 font-ui text-sm text-fg shadow-pop",
        expired ? "border-danger/40" : status === "resumed" ? "border-success/40" : "border-line",
      )}
    >
      <div className="min-w-0 flex-1">
        {expired ? (
          <>
            <p className="font-semibold">Your session expired. Sign in again</p>
            <p className="mt-0.5 text-fg-muted">Sign in in a new tab. This page and anything you've typed stay here; once you're back, try your last action again.</p>
            <Button asChild size="sm" variant="primary" className="mt-2.5">
              <a href={loginUrl} target="_blank" rel="noopener noreferrer">
                Sign in again
              </a>
            </Button>
          </>
        ) : status === "resumed" ? (
          <p className="font-medium">You're signed in again. Try your last action again.</p>
        ) : (
          <>
            <p className="font-medium">Your view as a teammate ended, so you're back to seeing your own work.</p>
            <p className="mt-0.5 text-fg-muted">A view lasts an hour. You can start another from Viewing, at the top right.</p>
          </>
        )}
      </div>
      <Button variant="ghost" size="icon-sm" onClick={onDismiss} aria-label={expired ? "Dismiss the session expired message" : "Dismiss"}>
        <X />
      </Button>
    </div>
  );
}

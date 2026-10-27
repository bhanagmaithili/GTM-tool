import { Phone } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { dialNumber } from "./dialNumber";

/**
 * /dial?tel=+15551234567&name=Jane%20Doe, opened from a push notification on the rep's phone.
 *
 * Its one job is handing the number to the phone's dialer with a tel: link, which is reliable from a
 * page but not from the service worker. It works signed out, so an expired session never blocks a
 * call, and keeps a Call button for browsers that want a tap first.
 */
export default function DialPage() {
  const params = useMemo(() => new URLSearchParams(window.location.search), []);
  const tel = dialNumber(params.get("tel"));
  const name = params.get("name") || "";
  const [error, setError] = useState<string | null>(tel ? null : "The notification had no phone number.");

  useEffect(() => {
    if (!tel) return;
    // A moment's delay: some Android browsers drop a navigation fired while the page is still mounting.
    const handle = window.setTimeout(() => {
      try {
        window.location.href = `tel:${tel}`;
      } catch {
        setError("The dialer didn't open by itself. Tap Call.");
      }
    }, 50);
    return () => window.clearTimeout(handle);
  }, [tel]);

  return (
    <main data-ui="" className="grid min-h-dvh place-items-center bg-surface-raised px-4 font-ui text-fg">
      <div className="flex w-full max-w-sm flex-col items-center gap-2 rounded-xl border border-line bg-surface px-6 py-8 text-center shadow-pop">
        <p className="text-xs font-medium tracking-wide text-fg-muted uppercase">{name ? `Calling ${name}` : "Calling"}</p>
        <p className="text-2xl font-semibold break-all tabular-nums">{tel || "No number"}</p>
        <p className="mb-4 text-sm text-fg-muted">{error ?? "Opening your phone's dialer…"}</p>
        {tel ? (
          <a
            href={`tel:${tel}`}
            className="flex h-12 w-full items-center justify-center gap-2 rounded-lg bg-ink text-base font-semibold text-ink-fg hover:bg-ink-hover focus-visible:ring-2 focus-visible:ring-brand focus-visible:outline-none"
          >
            <Phone aria-hidden className="size-4" /> Call {name || tel}
          </a>
        ) : null}
      </div>
    </main>
  );
}

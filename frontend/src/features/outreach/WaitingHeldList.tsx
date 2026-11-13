import { Link } from "react-router-dom";

import type { WaitingHeld, WaitingSummary } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";

/** Campaigns that haven't started for a reason other than room: Not a fit, a rejected person, an account on hold, a campaign not live, or a start date. Never ended for the rep; they decide. */
export function WaitingHeldList({ held }: { held?: WaitingHeld[] }) {
  if (!held?.length) return null;
  return (
    <section aria-label="Waiting, won't start" className="flex flex-col gap-1 rounded-md border border-line bg-surface-overlay px-3 py-2 text-sm text-fg">
      <p className="text-xs text-fg-muted">Not waiting for room: these haven&apos;t started, each for the reason shown. End the campaign on the prospect if it shouldn&apos;t go ahead.</p>
      <ul className="flex flex-col gap-1">
        {held.map((one) => (
          <li key={one.contact_id}>
            <Link className="font-medium underline-offset-2 hover:underline" to={`/prospects/${one.contact_id}`} target="_blank" rel="noopener noreferrer" onClick={(event) => event.stopPropagation()}>
              {one.name ?? "Someone"}
            </Link>
            {one.account ? <span className="text-fg-muted"> at {one.account}</span> : null}: {one.note}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** What the room comes to, once, above the people waiting for it. Falls back to the plain count when there's no summary. */
export function WaitingSummaryLine({ summary, waiting }: { summary?: WaitingSummary | null; waiting: number }) {
  if (!summary) return waiting ? <p className="text-xs text-fg-muted">{formatNumber(waiting)} waiting for room in your day. They start on their own as your inboxes free up.</p> : null;
  return (
    <p className="text-xs text-fg-muted">
      {summary.note} They start on their own, oldest first.{" "}
      <Link to={summary.link} className="text-accent hover:underline">
        {summary.link_label}
      </Link>
    </p>
  );
}

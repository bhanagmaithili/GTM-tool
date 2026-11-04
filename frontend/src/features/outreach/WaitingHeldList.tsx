import { Link } from "react-router-dom";

import type { WaitingHeld } from "@/shared/api/generated/model";

/** Waiting campaigns that won't start: the account is Not a fit, or the person was rejected. Never ended for the rep; they decide. */
export function WaitingHeldList({ held }: { held?: WaitingHeld[] }) {
  if (!held?.length) return null;
  return (
    <section aria-label="Waiting, won't start" className="flex flex-col gap-1 rounded-md border border-line bg-surface-overlay px-3 py-2 text-sm text-fg">
      <p className="text-xs text-fg-muted">Waiting, but these won&apos;t start. End the campaign on the prospect if it shouldn&apos;t go ahead.</p>
      <ul className="flex flex-col gap-1">
        {held.map((one) => (
          <li key={one.contact_id}>
            <Link className="font-medium underline-offset-2 hover:underline" to={`/prospects/${one.contact_id}`}>
              {one.name ?? "Someone"}
            </Link>
            {one.account ? <span className="text-fg-muted"> at {one.account}</span> : null}: {one.note}
          </li>
        ))}
      </ul>
    </section>
  );
}

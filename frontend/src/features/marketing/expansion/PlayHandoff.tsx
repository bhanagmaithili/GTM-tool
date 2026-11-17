import { Link } from "react-router-dom";

import { formatDate } from "@/shared/lib/format";

// TODO(Build): drop this type once the OpenAPI client is regenerated (handed_to and handed_on are new on the play).
export interface HandoffFields {
  deal_id?: string | null;
  draft_id?: string | null;
  handed_to?: { id: string; name: string } | null;
  handed_on?: string | null;
}

/** What accepting a play made: the expansion deal and the draft email on the owner's Review & send, and who got them. Read-only; nothing here sends anything. */
export function PlayHandoff({ play }: { play: HandoffFields }) {
  if (!play.deal_id) return null;
  return (
    <section aria-label="What accepting made" className="flex flex-col gap-1 rounded-lg border border-border bg-surface px-4 py-3 text-sm">
      <h3 className="font-medium">What accepting made</h3>
      <p className="text-fg-muted">
        Handed to {play.handed_to?.name ?? "the account’s AE"}
        {play.handed_on ? ` on ${formatDate(play.handed_on)}` : ""}.
      </p>
      <ul className="flex flex-col gap-1">
        <li>
          <Link className="text-accent underline" to={`/deals/${play.deal_id}`}>
            Open the expansion deal
          </Link>
        </li>
        {play.draft_id ? (
          <li>
            <Link className="text-accent underline" to="/review-send">
              Open Review &amp; send (the draft email waits there, unsent)
            </Link>
          </li>
        ) : null}
      </ul>
    </section>
  );
}

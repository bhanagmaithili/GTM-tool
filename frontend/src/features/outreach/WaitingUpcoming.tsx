import { useState } from "react";
import { Link } from "react-router-dom";

import type { StartsLater } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Button } from "@/shared/ui";
import { EndCampaignsDialog } from "./EndCampaignsDialog";
import { useWaitingActions } from "./waitingActions";
import { personHref } from "@/shared/session/workspaceHref";

/** People only scheduled to start later (a Nurture, a start date): not a to-do, so they're in Upcoming as "Returns on 10 Feb", with why. The rep can still end the campaign or keep it out of sight (Rakesh, 14 Nov 2026). */
export function WaitingUpcoming({ later, onChanged }: { later?: StartsLater[]; onChanged: () => void }) {
  const [ending, setEnding] = useState<StartsLater | null>(null);
  const act = useWaitingActions(onChanged);
  if (!later?.length) return null;
  return (
    <>
      <ul className="flex flex-col divide-y divide-line-subtle" aria-label="Returning later">
        {later.map((one) => (
          <li key={one.enrollment_id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 py-2 text-sm">
            <span>
              <Link className="font-medium underline-offset-2 hover:underline" to={personHref(one.contact_id)} target="_blank" rel="noopener noreferrer">
                {one.name ?? "Someone"}
              </Link>
              {one.account ? <span className="text-fg-muted"> at {one.account}</span> : null} <span className="text-fg-muted">· Returns on {formatDate(one.starts_on)}.</span> <span className="text-xs text-fg-muted">{one.note}</span>
            </span>
            <span className="flex shrink-0 gap-1">
              <Button size="xs" variant="ghost" disabled={act.busy} onClick={() => setEnding(one)}>
                End campaign
              </Button>
              <Button size="xs" variant="ghost" disabled={act.busy} onClick={() => void act.keep([one])}>
                Hide
              </Button>
            </span>
          </li>
        ))}
      </ul>
      {ending ? <EndCampaignsDialog names={[ending.name ?? "Someone"]} busy={act.busy} onCancel={() => setEnding(null)} onEnd={() => void act.end([ending]).then((ok) => ok && setEnding(null))} /> : null}
    </>
  );
}

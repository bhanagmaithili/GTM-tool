import { BellRing } from "lucide-react";
import { Link } from "react-router-dom";

import { useMyNudges } from "@/shared/api/generated/intake/intake";
import { formatRelative } from "@/shared/lib/format";

/** A marketing lead came in for someone you work: the top of Review & send until you act on that prospect (it closes by itself then). */
export function LeadNudges() {
  const nudges = useMyNudges({ query: { refetchInterval: 60_000 } }).data?.nudges ?? [];
  if (!nudges.length) return null;
  return (
    <section aria-label="Marketing leads for your prospects" className="flex flex-col gap-2 rounded-lg border border-warning bg-warning-soft p-3">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-fg">
        <BellRing aria-hidden className="size-4" /> New marketing leads for people you work ({nudges.length})
      </h2>
      <ul className="flex flex-col gap-2">
        {nudges.map((nudge) => (
          <li key={nudge.id} className="text-sm">
            <p className="font-medium text-fg">{nudge.title}</p>
            {nudge.description ? <p className="text-fg-muted">{nudge.description}</p> : null}
            <p className="flex flex-wrap gap-x-3 text-xs">
              <span className="text-fg-subtle">{formatRelative(nudge.created_at, new Date())}</span>
              {nudge.prospect_id ? <Link to={`/prospects/${nudge.prospect_id}`} target="_blank" rel="noopener noreferrer" className="text-accent underline">Open the prospect</Link> : null}
              {nudge.account_id ? <Link to={`/accounts/${nudge.account_id}`} target="_blank" rel="noopener noreferrer" className="text-accent underline">Open the account</Link> : null}
              {nudge.lead_email ? <Link to={`/marketing-inbound?status=duplicate&q=${encodeURIComponent(nudge.lead_email)}`} target="_blank" rel="noopener noreferrer" className="text-accent underline">Open the lead</Link> : null}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}

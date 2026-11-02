import { Check } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetMyMailboxes } from "@/shared/api/generated/mailboxes/mailboxes";
import { useGetOutreachInboxes } from "@/shared/api/generated/outreach/outreach";
import { cn } from "@/shared/lib/cn";
import { Button } from "@/shared/ui";

function Step({ n, done, title, detail, to }: { n: number; done: boolean; title: string; detail: string; to: string }) {
  return (
    <li className="flex min-w-0 items-center gap-3">
      <span aria-hidden className={cn("grid size-5 shrink-0 place-items-center rounded-full text-xs tabular-nums", done ? "bg-success-soft text-success" : "bg-surface-overlay text-fg-muted")}>
        {done ? <Check className="size-3" /> : n}
      </span>
      <div className="min-w-0 flex-1">
        <p className={cn("text-sm font-medium", done ? "text-fg-muted" : "text-fg")}>{title}</p>
        <p className="truncate text-xs text-fg-muted">{detail}</p>
      </div>
      {done ? null : (
        <Button asChild size="sm">
          <Link to={to}>Connect</Link>
        </Button>
      )}
    </li>
  );
}

/**
 * The first things a rep has to connect, until they have. Their beacon.li Gmail carries live deals and logs their email;
 * fresh campaign email only ever goes from their secondary inboxes.
 */
export function FirstSteps({ meId, runsCampaigns }: { meId: string | undefined; runsCampaigns: boolean }) {
  const mailboxes = useGetMyMailboxes({ query: { staleTime: 5 * 60_000 } });
  const inboxes = useGetOutreachInboxes({ query: { enabled: runsCampaigns, staleTime: 5 * 60_000 } });
  if (!mailboxes.data || (runsCampaigns && !inboxes.data)) return null;
  const gmail = mailboxes.data.state !== "none";
  const domains = inboxes.data?.domains ?? [];
  const outreach = !runsCampaigns || Boolean(inboxes.data?.inboxes.some((inbox) => inbox.owner.id === meId));
  if (gmail && outreach) return null;
  return (
    <section aria-label="Get set up" data-tour="myday-first-steps" className="flex min-w-0 flex-col gap-2 rounded-lg border border-line p-3">
      <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Get set up</h2>
      <ol className="flex flex-col gap-2">
        <Step n={1} done={gmail} title="Connect your beacon.li Gmail" detail="Emails on your deals go from here, and your email reaches the CRM." to="/settings/email" />
        {runsCampaigns ? (
          <Step n={2} done={outreach} title="Connect your outreach inboxes" detail={`Campaign email goes from these${domains.length ? `, on ${domains.join(" or ")}` : ""}.`} to="/settings/inboxes" />
        ) : null}
      </ol>
    </section>
  );
}

import { ChevronDown } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { WaitingHeld, WaitingSummary } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Button } from "@/shared/ui";
import { EndCampaignsDialog } from "./EndCampaignsDialog";
import { useWaitingActions } from "./waitingActions";
import { personHref } from "@/shared/session/workspaceHref";

export { WaitingUpcoming } from "./WaitingUpcoming";

const GROUPS: { kind: string; label: string; end: string }[] = [
  { kind: "not_a_fit", label: "held as Not a fit", end: "End all Not a fit" },
  { kind: "account_hold", label: "on an account on hold", end: "End all on hold" },
  { kind: "campaign_off", label: "in a campaign that isn't live", end: "End all" },
  { kind: "other", label: "held for another reason", end: "End all" },
];

/**
 * Campaigns that haven't started for a reason other than room or a start date (Rakesh, 14 Nov 2026): one line that opens on a click, gone when empty. Each person has End campaign or Keep waiting
 * (hidden until the reason changes), and each group has End all, which says how many first. Only the rep's own click ends anything. A start date is in Upcoming.
 */
export function WaitingHeldList({ held, onChanged = () => undefined }: { held?: WaitingHeld[]; onChanged?: () => void }) {
  const [open, setOpen] = useState(false);
  const [ending, setEnding] = useState<WaitingHeld[] | null>(null);
  const act = useWaitingActions(onChanged);
  if (!held?.length) return null;
  const groups = GROUPS.map((group) => ({ ...group, people: held.filter((one) => (GROUPS.some((g) => g.kind === one.kind) ? one.kind : "other") === group.kind) })).filter((group) => group.people.length);
  const line = groups.map((group) => `${formatNumber(group.people.length)} ${group.label}`).join(", ");
  return (
    <section aria-label="Waiting, won't start" className="flex flex-col gap-1 rounded-md border border-line bg-surface-overlay px-3 py-2 text-sm text-fg">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center justify-between gap-2 text-left">
        <span>
          {line}. <span className="text-xs text-fg-muted">They haven&apos;t started and aren&apos;t waiting for room.</span>
        </span>
        <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-fg-muted transition-transform", open && "rotate-180")} />
      </button>
      {open
        ? groups.map((group) => (
            <div key={group.kind} className="flex flex-col gap-1 border-t border-line-subtle pt-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-fg-muted">
                  {formatNumber(group.people.length)} {group.label}
                </span>
                <Button size="xs" variant="secondary" disabled={act.busy} onClick={() => setEnding(group.people)}>
                  {group.end} ({group.people.length})
                </Button>
              </div>
              <ul className="flex flex-col gap-1">
                {group.people.map((one) => (
                  <li key={one.enrollment_id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                    <span>
                      <Link className="font-medium underline-offset-2 hover:underline" to={personHref(one.contact_id)} target="_blank" rel="noopener noreferrer" onClick={(event) => event.stopPropagation()}>
                        {one.name ?? "Someone"}
                      </Link>
                      {one.account ? <span className="text-fg-muted"> at {one.account}</span> : null}: {one.note}
                    </span>
                    <span className="flex shrink-0 gap-1">
                      <Button size="xs" variant="ghost" disabled={act.busy} onClick={() => setEnding([one])}>
                        End campaign
                      </Button>
                      <Button size="xs" variant="ghost" disabled={act.busy} onClick={() => void act.keep([one])}>
                        Keep waiting
                      </Button>
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ))
        : null}
      {ending ? <EndCampaignsDialog names={ending.map((one) => one.name ?? "Someone")} busy={act.busy} onCancel={() => setEnding(null)} onEnd={() => void act.end(ending).then((ok) => ok && setEnding(null))} /> : null}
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

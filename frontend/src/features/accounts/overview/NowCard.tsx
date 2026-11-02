import { useMemo } from "react";
import { Link } from "react-router-dom";

import { ZippyMark } from "@/features/zippy/ZippyMark";
import { useGetAccountEngagement, useGetAccountSignals } from "@/shared/api/generated/accounts/accounts";
import { useGetDealCycle } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { useGetDealOptions, useListDeals } from "@/shared/api/generated/deals/deals";
import type { AccountDetail, DealCard } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Button, Skeleton } from "@/shared/ui";
import { nextLine, primaryAction } from "./nextStep";

function dueWords(due: string, now: Date): { text: string; overdue: boolean } {
  const at = new Date(due);
  const overdue = at.getTime() < now.getTime();
  const days = Math.round((at.getTime() - now.getTime()) / 86_400_000);
  if (overdue) return { text: `overdue ${formatRelative(due, now)}`, overdue };
  if (days === 0) return { text: "due today", overdue };
  return { text: days < 7 ? `due ${at.toLocaleDateString(undefined, { weekday: "short" })}` : `due ${at.toLocaleDateString(undefined, { day: "numeric", month: "short" })}`, overdue };
}

function DealLine({ deal, stage, now }: { deal: DealCard; stage: string; now: Date }) {
  const due = deal.next_step_due_at ? dueWords(deal.next_step_due_at, now) : null;
  return (
    <li className="min-w-0 text-sm sm:truncate">
      <Link to={`/deals/${deal.id}`} className="font-medium text-fg hover:underline">
        {deal.name}
      </Link>
      <span className="text-fg-muted"> · {stage}</span>
      {due ? <span className={due.overdue ? "text-danger" : "text-fg-muted"}> · {due.text}</span> : null}
    </li>
  );
}

interface Props {
  account: AccountDetail;
  canAssign: boolean;
  canEdit: boolean;
  isOwner: boolean;
  onAssign: () => void;
  onSequence: () => void;
  onNote: () => void;
}

/** Where it stands: the open deal, how it's going, what's next and the last touch either way, on one card. */
export function NowCard({ account, canAssign, canEdit, isOwner, onAssign, onSequence, onNote }: Props) {
  const now = useNow();
  const { data: options } = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  const deals = useListDeals({ account_id: account.id });
  const engagement = useGetAccountEngagement(account.id);
  const signals = useGetAccountSignals(account.id);
  const active = useMemo(() => new Set((options?.stages ?? []).filter((stage) => stage.group === "active").map((stage) => stage.id)), [options]);
  const open = (deals.data?.items ?? []).filter((deal) => active.has(deal.stage));
  const first = open[0];
  const cycle = useGetDealCycle(first?.id ?? "", { query: { enabled: Boolean(first) } });
  if (deals.isLoading || engagement.isLoading) return <Skeleton className="h-28 rounded-xl" />;

  const stageLabel = (id: string) => options?.stages.find((stage) => stage.id === id)?.label ?? id;
  const detail = engagement.data?.engagement;
  const state = first?.engagement ?? detail;
  const next = nextLine({ note: cycle.data?.note as Record<string, unknown> | null | undefined, dealNextStep: first?.next_step, alertNextStep: signals.data?.intent?.alert?.next_step });
  const anyInSequence = (engagement.data?.committee ?? []).some((role) => role.people.some((person) => person.sequence_status && !["ready", "research_needed"].includes(person.sequence_status)));
  const primary = primaryAction({ canAssign, unowned: !account.owner && !account.sdr, openDeal: first, prospects: account.prospect_count, anyInSequence, isOwner, canEdit, customer: account.is_customer });
  const untouched = !first && (!detail || detail.state === "not_started");

  const button = primary ? (
    primary.kind === "open_deal" ? (
      <Button asChild size="sm" variant="primary" data-tour="account-now-primary">
        <Link to={`/deals/${primary.dealId}`}>Open deal</Link>
      </Button>
    ) : (
      <Button size="sm" variant="primary" data-tour="account-now-primary" onClick={primary.kind === "assign" ? onAssign : primary.kind === "sequence" ? onSequence : onNote}>
        {primary.kind === "assign" ? "Assign owners" : primary.kind === "sequence" ? "Add people to a sequence" : "Add a note"}
      </Button>
    )
  ) : null;

  return (
    <section data-tour="account-now" aria-label="Where it stands" className="flex flex-col gap-2 rounded-xl bg-surface-raised p-4 shadow-card">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="mb-1 text-xs font-medium tracking-wide text-fg-subtle uppercase">Where it stands</h2>
          {open.length ? (
            <ul className="flex flex-col gap-0.5">
              {open.slice(0, 2).map((deal) => (
                <DealLine key={deal.id} deal={deal} stage={stageLabel(deal.stage)} now={now} />
              ))}
              {open.length > 2 ? (
                <li className="text-xs">
                  <Link to="?tab=deals" className="text-fg-muted hover:underline">
                    +{open.length - 2} more
                  </Link>
                </li>
              ) : null}
            </ul>
          ) : untouched ? (
            <p className="text-sm text-fg">{account.is_customer ? "A customer, with no open deal." : "Not started. Nobody has reached anyone here yet."}</p>
          ) : null}
        </div>
        {button}
      </div>
      {account.account_status_reason?.trim() ? (
        <p className="text-sm">
          <span className="font-medium text-fg-muted">Why this status</span>
          <span className="text-fg-muted"> · {account.account_status_reason.trim()}</span>
        </p>
      ) : null}
      {state && !untouched ? (
        <p className="text-sm">
          <span className={state.state === "waiting_on_us" ? "font-medium text-warning" : "font-medium text-fg-muted"}>{state.label}</span>
          {state.reason ? <span className="text-fg-muted"> · {state.reason}</span> : null}
        </p>
      ) : null}
      {next ? (
        <p className="flex items-start gap-1.5 text-sm text-fg">
          <ZippyMark className="mt-0.5 size-3.5 shrink-0" />
          <span className="min-w-0">
            Next: {next.text} <span className="text-xs text-fg-subtle">({next.by})</span>
          </span>
        </p>
      ) : null}
      {detail && !untouched ? (
        <p className="text-xs text-fg-subtle">
          {detail.last_rep ? `Us: ${detail.last_rep.label} ${formatRelative(detail.last_rep.at, now)}` : "Nothing from us yet"} ·{" "}
          {detail.last_client ? `Them: ${detail.last_client.label} ${formatRelative(detail.last_client.at, now)}` : "Nothing from them in 90 days"}
        </p>
      ) : null}
    </section>
  );
}

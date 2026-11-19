import { useQueryClient } from "@tanstack/react-query";
import { Briefcase } from "lucide-react";
import { Link } from "react-router-dom";

import { SetOwner } from "@/features/dealcycle/SetOwner";
import { waitingOnAnswer } from "@/features/dealcycle/waitingOnAnswer";
import { askDealUpdate, getGetDayReviewQueryKey } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { Attainment, DayReview, ReviewDeal, ReviewItem, TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { compactMoney } from "@/shared/lib/money";
import { Button, toast, type TagColor } from "@/shared/ui";
import { QueueRow } from "../queue/QueueRow";
import { SdrRollup } from "./SdrRollup";
import { UNTOUCHED_LEADS } from "../queue/kinds/targets";
import type { RowParts } from "../queue/kinds/shared";

const pct = (value: number | null | undefined) => (value === null || value === undefined ? "—" : `${Math.round(value)}%`);
const TAG_ORDER = ["waiting_on_us", "gone_quiet", "not_started", "chasing", "cooling"];
// Someone who owns deals from outside the sales pod, partnerships say, isn't who this block chases.
const ON_THE_POD = new Set(["ae", "sdr", "sales_head", "ceo"]);

function Number_({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="min-w-0">
      <p className="text-xl font-semibold tracking-tight text-fg tabular-nums">{value}</p>
      <p className="truncate text-xs text-fg-muted">{label}</p>
      {detail ? <p className="truncate text-xs text-fg-subtle">{detail}</p> : null}
    </div>
  );
}

function useAskUpdate() {
  const queryClient = useQueryClient();
  return async (dealId: string) => {
    try {
      await askDealUpdate(dealId);
      toast.success("Asked for an update");
      void queryClient.invalidateQueries({ queryKey: getGetDayReviewQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't send");
    }
  };
}

function askButton(deal: { deal_id: string; deal_name: string; owner?: { name: string } | null }, now: Date, ask: (dealId: string) => void, asked?: string | null, answered?: string | null): RowParts["primary"] {
  return (ink) =>
    !deal.owner ? (
      <SetOwner dealId={deal.deal_id} dealName={deal.deal_name} variant={ink} />
    ) : waitingOnAnswer(asked, answered, now) ? (
      <Button size="sm" disabled>
        Asked {formatRelative(asked, now)}
      </Button>
    ) : (
      <Button size="sm" variant={ink} onClick={() => ask(deal.deal_id)}>
        {asked ? "Ask again" : "Ask for update"}
      </Button>
    );
}

const dealHref = (id: string) => `/deals/${id}?tab=cycle`;

function escalationParts(row: ReviewItem, now: Date, ask: (dealId: string) => void): RowParts {
  return {
    kind: "escalation",
    mark: <Briefcase />,
    title: `${row.deal_name} · ${row.text}`,
    href: dealHref(row.deal_id),
    subtitle: `${row.owner?.name ?? "No owner"} · ${row.days} days`,
    tag: { label: "Escalation", color: "amber" },
    primary: askButton(row, now, ask),
    label: `Escalation on ${row.deal_name}: ${row.text}`,
  };
}

function dealParts(row: ReviewDeal, now: Date, ask: (dealId: string) => void): RowParts {
  const state = row.engagement?.state;
  const color: TagColor = state === "waiting_on_us" ? "amber" : "gray";
  const nextBest = row.note?.next_action ? String(row.note.next_action) : null;
  return {
    kind: "deal_move",
    mark: <Briefcase />,
    title: row.deal_name,
    href: dealHref(row.deal_id),
    subtitle: (row.update_answer ? [row.owner?.name, row.update_answer, formatRelative(row.update_answered_at, now)] : [row.owner?.name, nextBest ?? row.flags[0]]).filter(Boolean).join(" · "),
    tag: row.engagement?.label ? { label: row.engagement.label, color } : undefined,
    primary: askButton(row, now, ask, row.update_asked_at, row.update_answered_at),
    label: `${row.deal_name}${row.engagement?.label ? `, ${row.engagement.label}` : ""}`,
  };
}

interface Props {
  attainment: Attainment | undefined;
  review: DayReview | undefined;
  team?: TeamMember[];
  /** "Inbound: N leads waiting on sales", for owners. */
  inboundWaiting?: number | null;
  now: Date;
  /** Someone viewing as a leader sees the buttons, greyed. */
  canAct?: boolean;
}

/** For whoever runs the team: four numbers, who needs a nudge, and the way to the rest. Exceptions, not a dashboard. */
export function TeamBlock({ attainment: a, review, team, inboundWaiting, now, canAct = true }: Props) {
  const ask = useAskUpdate();
  const roles = new Map((team ?? []).map((member) => [member.id, member.role]));
  const onThePod = (row: { owner?: { id: string } | null }) => {
    const role = row.owner ? roles.get(row.owner.id) : undefined;
    return !role || ON_THE_POD.has(role);
  };
  const deals = [...(review?.deals ?? [])].filter(onThePod).sort((x, y) => {
    const rank = (deal: ReviewDeal) => {
      const at = TAG_ORDER.indexOf(deal.engagement?.state ?? "");
      return at < 0 ? TAG_ORDER.length : at;
    };
    return rank(x) - rank(y);
  });
  const escalations = (review?.escalations ?? []).filter(onThePod).slice(0, 5);
  const rows = [
    ...escalations.map((row) => ({ id: `esc:${row.deal_id}:${row.text}`, parts: escalationParts(row, now, ask) })),
    ...deals.slice(0, Math.max(0, 5 - escalations.length)).map((row) => ({ id: `deal:${row.deal_id}`, parts: dealParts(row, now, ask) })),
  ];
  const summary = review
    ? [
        review.no_owner?.length ? `${review.no_owner.length} live ${review.no_owner.length === 1 ? "deal" : "deals"} with no owner` : null,
        review.decisions.length ? `${review.decisions.length} qualified decisions pending` : null,
        review.commitments.length ? `${review.commitments.length} commitments overdue` : null,
        review.drafts.length ? `${review.drafts.length} drafts waiting over 24 hours` : null,
      ].filter(Boolean)
    : [];
  return (
    <section data-tour="myday-team" aria-label="The team" className="flex min-w-0 flex-col gap-3">
      <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase">The team</h2>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        {a ? <Number_ label={`${a.quarter_label} attainment`} value={pct(a.attainment)} detail={`${compactMoney(a.closed)} of ${compactMoney(a.quota)}`} /> : null}
        {a ? <Number_ label="Pipeline coverage" value={pct(a.coverage)} detail={`${compactMoney(a.pipeline ?? 0)} of ${compactMoney(a.pipeline_goal)}`} /> : null}
        {review ? <Number_ label="Deals not engaged" value={String(review.deals.length)} /> : null}
        {review ? <Number_ label="Escalations" value={String(review.escalations.length)} /> : null}
      </div>
      {team ? <SdrRollup team={team} /> : null}
      {rows.length ? (
        <>
          <h3 className="text-xs font-medium text-fg-muted">Needs you</h3>
          <ul aria-label="Needs you" className="min-w-0 divide-y divide-line-subtle">
            {rows.map((row) => (
              <QueueRow key={row.id} id={row.id} parts={row.parts} canAct={canAct} focused={false} ink={false} />
            ))}
          </ul>
        </>
      ) : null}
      <p className="text-xs text-fg-muted">
        {summary.length ? `${summary.join(" · ")} · ` : ""}
        <Link to="/day-review" className="text-accent hover:underline">
          See Day review →
        </Link>
      </p>
      {inboundWaiting ? (
        <p className="text-xs text-fg-muted">
          Inbound: {inboundWaiting} {inboundWaiting === 1 ? "lead" : "leads"} waiting on sales.{" "}
          <Link to={UNTOUCHED_LEADS} className="text-accent hover:underline">
            Open the leads →
          </Link>
        </p>
      ) : null}
    </section>
  );
}

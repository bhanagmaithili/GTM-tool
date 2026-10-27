import type { Outcomes } from "@/shared/api/generated/model";
import type { DashboardSummary } from "@/shared/api/legacyDashboard";
import { formatNumber } from "@/shared/lib/format";
import { Skeleton } from "@/shared/ui";
import { compactMoney, delta, SMALL_BASE } from "./charts/delta";
import { StatTile } from "./charts/StatTile";
import { deals } from "./labels";

interface Props {
  summary: DashboardSummary;
  outcomes: Outcomes | undefined;
  previousName: string;
  onOpenWon: () => void;
  onOpenCreated: () => void;
  onOpenPipeline: () => void;
}

const days = (value: number | null | undefined) => (value === null || value === undefined ? "—" : `${Math.round(value)} days`);

/** The six numbers a Monday starts with: two that predict (new pipeline, demos), three that report (won, win rate, cycle), and what's open now. */
export function Headline({ summary, outcomes, previousName, onOpenWon, onOpenCreated, onOpenPipeline }: Props) {
  const o = outcomes?.period;
  const p = outcomes?.previous;
  const vs = (value: string) => (previousName ? `${value} in ${previousName}` : undefined);
  const smallWinRate = (o?.win_rate.of ?? 0) < SMALL_BASE;
  return (
    <section aria-label="Headline numbers" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      {o && p ? (
        <StatTile
          label="New pipeline"
          value={compactMoney(o.created_value)}
          detail={`${formatNumber(o.created)} deals created`}
          hint="The amount of every deal created in the period: tomorrow's wins start here."
          delta={delta(o.created_value, p.created_value, { money: true })}
          previous={vs(compactMoney(p.created_value))}
          onOpen={o.created ? onOpenCreated : undefined}
        />
      ) : (
        <Skeleton className="h-24" />
      )}
      <StatTile
        label="Demos done"
        value={formatNumber(summary.demo_done_count)}
        hint="Companies whose demo first happened in the period."
        delta={delta(summary.demo_done_count, summary.prev_demo_done_count)}
        previous={vs(formatNumber(summary.prev_demo_done_count))}
      />
      <StatTile
        label="Won"
        value={compactMoney(summary.closed_won_value)}
        detail={deals(summary.closed_won_count)}
        hint="Deals won in the period and the sum of their amounts."
        delta={delta(summary.closed_won_value, summary.prev_closed_won_value, { money: true })}
        previous={vs(compactMoney(summary.prev_closed_won_value))}
        tone={summary.closed_won_count ? "good" : "default"}
        onOpen={summary.closed_won_count ? onOpenWon : undefined}
      />
      {o && p ? (
        <StatTile
          label="Win rate"
          value={o.win_rate.pct === null ? "—" : `${Math.round(o.win_rate.pct)}%`}
          detail={o.win_rate.of ? `${o.win_rate.hits} won of ${o.win_rate.of} that ended${smallWinRate ? " · small sample" : ""}` : "No deals ended"}
          hint="Won ÷ (won + lost) among deals that ended in the period. Lost: Closed Lost, or Not a Fit, Cold or Nurture after being qualified. Earlier exits are disqualifications and don't count."
          previous={p.win_rate.of ? vs(`${Math.round(p.win_rate.pct ?? 0)}% (${p.win_rate.hits} of ${p.win_rate.of})`) : undefined}
          muted={smallWinRate}
        />
      ) : (
        <Skeleton className="h-24" />
      )}
      {o ? (
        <StatTile
          label="Sales cycle"
          value={days(o.cycle_median_days)}
          detail={o.won ? `Median of ${o.won} wins · slowest quarter ${days(o.cycle_p75_days)}` : "No wins in the period"}
          hint="Days from a deal's creation to its win, for the deals won in the period. The median, so one long POC doesn't skew it."
        />
      ) : (
        <Skeleton className="h-24" />
      )}
      <StatTile
        label="Open pipeline"
        value={compactMoney(summary.pipeline_amount)}
        detail={`${formatNumber(summary.active_deals)} deals · ${compactMoney(summary.weighted_pipeline_amount)} weighted`}
        hint="Every live open deal right now; weighted multiplies each by its stage's probability from Analytics settings."
        onOpen={onOpenPipeline}
      />
    </section>
  );
}

import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { Meter } from "@/features/plan/Meter";
import { percentText, show } from "@/features/plan/planFormat";
import type { AeCard, Measure, Scorecard, SdrCard } from "@/shared/api/generated/model";
import { callsToday } from "@/shared/api/legacyAnalytics";
import { formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Tooltip } from "@/shared/ui";
import { RailBlock } from "./RailBlock";

function MeasureRow({ measure }: { measure: Measure }) {
  return (
    <li className="flex items-baseline justify-between gap-2 text-xs">
      <span className="min-w-0 truncate text-fg-muted">{measure.label}</span>
      <span className="shrink-0 text-fg tabular-nums">
        {show(measure.value, measure.unit)}
        {measure.target !== null && measure.target !== undefined ? ` / ${show(measure.target, measure.unit)}` : ""}
      </span>
    </li>
  );
}

function SdrPlan({ card, showCalls }: { card: SdrCard; showCalls: boolean }) {
  const today = useQuery({ queryKey: ["calls-today"], queryFn: callsToday, staleTime: 60_000, enabled: showCalls });
  const behind = Math.ceil(card.expected_by_now - card.points);
  return (
    <>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-xs text-fg-muted">Points · {card.month_label}</span>
        <span className="text-sm font-medium text-fg tabular-nums">
          {formatNumber(card.points)} / {formatNumber(card.quota)}
        </span>
      </div>
      <Meter percent={card.attainment} quiet />
      {card.pending_meetings > 0 ? (
        <p className="text-xs text-fg-muted">
          {formatNumber(card.pending_meetings)} meeting{card.pending_meetings === 1 ? "" : "s"} waiting on the AE's call{card.pending_points ? ` (${formatNumber(card.pending_points)} points)` : ""}
        </p>
      ) : null}
      {behind > 0 ? <p className="text-xs text-fg-muted">{formatNumber(behind)} behind pace</p> : <p className="text-xs text-success">On pace</p>}
      <Tooltip
        content={
          <ul className="flex flex-col gap-0.5">
            {card.activity.map((measure) => (
              <li key={measure.key}>
                {measure.label}: {show(measure.value, measure.unit)}
                {measure.target !== null && measure.target !== undefined ? ` of ${show(measure.target, measure.unit)}` : ""}
              </li>
            ))}
          </ul>
        }
      >
        <p className="w-fit text-xs text-fg-muted">{card.gate_met ? "Activity gate met" : "Activity gate: not yet"}</p>
      </Tooltip>
      {today.data ? <p className="text-xs text-fg-muted tabular-nums">Calls today {formatNumber(today.data.total)}</p> : null}
    </>
  );
}

function AePlan({ card }: { card: AeCard }) {
  const activity = card.activity.filter((measure) => measure.tracked).slice(0, 3);
  const pipeline = card.pipeline.filter((measure) => measure.tracked).slice(0, 1);
  return (
    <>
      <div className="flex items-baseline justify-between gap-2">
        <span className="min-w-0 truncate text-xs text-fg-muted">{card.quarter_label} · first-year ACV</span>
        <span className="shrink-0 text-xs text-fg-muted tabular-nums">{percentText(card.quarter_attainment)}</span>
      </div>
      <p className="text-sm font-medium text-fg tabular-nums">
        {money(card.quarter_booked, "USD")} <span className="font-normal text-fg-muted">of {card.quarter_quota ? money(card.quarter_quota, "USD") : "no quota yet"}</span>
      </p>
      <Meter percent={card.quarter_attainment} quiet />
      {card.next_gate ? <p className="text-xs text-fg-muted">Next gate {card.next_gate}%</p> : null}
      {activity.length || pipeline.length ? (
        <ul className="mt-1 flex flex-col gap-1">
          {[...activity, ...pipeline].map((measure) => (
            <MeasureRow key={measure.key} measure={measure} />
          ))}
        </ul>
      ) : null}
    </>
  );
}

function planSummary(card: Scorecard): string {
  if (card.sdr) return `${formatNumber(card.sdr.points)} of ${formatNumber(card.sdr.quota)} points`;
  if (card.ae) return `${percentText(card.ae.quarter_attainment)} of ${card.ae.quarter_label}`;
  return "";
}

/** What this person is paid on, from the same numbers as the Sales plan. An SDR sees points, never money. */
export function PlanRail({ card, isMe }: { card: Scorecard | undefined; isMe: boolean }) {
  if (!card || (!card.sdr && !card.ae)) return null;
  return (
    <RailBlock id="myday-plan" label={`${isMe ? "Your" : "Their"} plan`} summary={planSummary(card)} tour="myday-plan">
      {card.sdr ? <SdrPlan card={card.sdr} showCalls={isMe} /> : card.ae ? <AePlan card={card.ae} /> : null}
      <Link to="/plan" className="text-xs text-fg-muted hover:text-fg hover:underline">
        Sales plan →
      </Link>
    </RailBlock>
  );
}

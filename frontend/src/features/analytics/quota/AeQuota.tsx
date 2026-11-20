import { Link } from "react-router-dom";

import type { AeCard } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { FigureLink } from "@/features/plan/FigureLink";
import { FirstMeetingRows } from "@/features/plan/FirstMeetingRows";
import { rowsBelowGate } from "@/features/plan/gateRows";
import { quotaWindow } from "@/features/plan/quotaWindow";
import { MeasureList } from "@/features/plan/MeasureList";
import { Meter } from "@/features/plan/Meter";
import { dealsLink, meetingsLink, type PlanPeriod } from "@/features/plan/planFilter";
import { percentText } from "@/features/plan/planFormat";
import { Card, CardBody, CardHeader, Tag, Tooltip } from "@/shared/ui";

function Line({ label, value, of, percent, to }: { label: string; value: number; of: number; percent: number | null; to?: string }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3 text-sm">
        <span className="text-fg-muted">{label}</span>
        <span className="text-fg-muted tabular-nums">
          <span className="text-lg font-semibold text-fg">
            <FigureLink to={to} count={value}>
              {money(value, "USD")}
            </FigureLink>
          </span>{" "}
          of {of ? money(of, "USD") : "no quota yet"} · {percentText(percent)}
        </span>
      </div>
      <Meter percent={percent} />
    </div>
  );
}

/** An AE's closures against the quarter's quota, the pipeline needed for next quarter, activity, and the meetings waiting on their call. */
export function AeQuota({ card, gateLine, userId }: { card: AeCard; gateLine: number; userId: string }) {
  const inQuarter = card.quarter_won;
  const pipelineCover = card.pipeline_needed ? Math.round((100 * card.open_pipeline) / card.pipeline_needed) : null;
  const newQualified = card.pipeline.filter((m) => m.key === "new_qualified");
  const period: PlanPeriod = card.period === "quarter" ? "quarter" : "month";
  const below = rowsBelowGate([...card.activity, ...card.pipeline], gateLine);
  const links = {
    qualified_first_meetings: meetingsLink("qualified", userId, period),
    self_sourced: meetingsLink("self_sourced", userId, period),
    marked_on_time: meetingsLink("marked", userId, period),
    updated_in_time: meetingsLink("held", userId, period),
    roi_reviews: meetingsLink("roi_review", userId, period),
    new_qualified: dealsLink("new_qualified", userId, period),
  };
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader title={`Closures · ${card.quarter_label}`} actions={card.ramp ? <Tag color="blue">{card.ramp}</Tag> : null} />
        <CardBody className="flex flex-col gap-3" data-tour="quota-closures">
          <Line label="First-year ACV won this quarter" value={card.quarter_booked} of={card.quarter_quota} percent={card.quarter_attainment ?? null} to={dealsLink("won", userId, "quarter")} />
          {inQuarter.length ? (
            <ul className="flex flex-col divide-y divide-line-subtle text-sm">
              {inQuarter.map((deal) => (
                <li key={deal.id} className="flex items-center gap-3 py-1.5">
                  <Link to={`/deals/${deal.id}`} className="min-w-0 flex-1 truncate font-medium text-fg hover:underline">
                    {deal.name}
                  </Link>
                  <span className="text-fg-muted">{deal.won_on ? formatDay(deal.won_on) : ""}</span>
                  <span className="w-24 text-right font-medium text-fg tabular-nums">{money(deal.acv_usd, "USD")}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-fg-muted">Nothing won yet this quarter.</p>
          )}
          {card.won_without_amount ? (
            <p className="text-xs text-warning">
              <FigureLink to={dealsLink("won_no_amount", userId, "quarter")} count={card.won_without_amount}>
                {card.won_without_amount} deal{card.won_without_amount === 1 ? "" : "s"}
              </FigureLink>{" "}
              won this quarter ha{card.won_without_amount === 1 ? "s" : "ve"} no amount, so count as nothing. Add the first-year ACV on the deal.
            </p>
          ) : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Qualified pipeline by close date" />
        <CardBody className="flex flex-col gap-3" data-tour="quota-pipeline">
          <ul className="flex flex-col divide-y divide-line-subtle text-sm">
            {card.pipeline_buckets.map((bucket) => (
              <li key={bucket.key} className="flex flex-wrap items-baseline justify-between gap-x-3 py-1.5">
                <span className={bucket.key === "this" || bucket.key === "next" ? "text-fg" : "text-fg-muted"}>{bucket.label}</span>
                <span className="text-fg-muted tabular-nums">
                  <FigureLink to={dealsLink(`pipeline_${bucket.key}`, userId, "quarter")} count={bucket.deals}>
                    <span className="font-medium text-fg">{money(bucket.amount, "USD")}</span> · {bucket.deals} deal{bucket.deals === 1 ? "" : "s"}
                  </FigureLink>
                  {bucket.key === "this" ? ` against ${money(card.still_to_close, "USD")} still to close` : ""}
                </span>
              </li>
            ))}
          </ul>
          <p className="text-xs text-fg-muted">Deals with no close date, one beyond next quarter or one that has passed count in neither quarter.</p>
          <Line label={`${card.next_quarter_label} pipeline against 3× its quota (${money(card.next_quarter_quota, "USD")})`} value={card.open_pipeline} of={card.pipeline_needed} percent={pipelineCover} to={dealsLink("pipeline_next", userId, "quarter")} />
          <MeasureList measures={newQualified} line={100} links={links} />
        </CardBody>
      </Card>

      {card.waiting.length ? (
        <Card>
          <CardHeader
            title="First meetings waiting on your call"
            actions={
              <Link to={meetingsLink("waiting", userId, period)}>
                <Tag color="amber">{card.waiting.length}</Tag>
              </Link>
            }
          />
          <CardBody>
            <FirstMeetingRows meetings={card.waiting} who="sdr" empty="" />
          </CardBody>
        </Card>
      ) : null}

      <Card>
        <CardHeader
          title={`Activity this ${period}`}
          actions={
            <Tooltip content={`The quarterly bonus and accelerators need ${gateLine}% of the activity targets and both pipeline targets.`}>
              <span>
                <Tag color={card.gate_met ? "green" : "amber"} dot>
                  {card.gate_met ? "Gate met" : below ? `Gate not met yet: ${below}` : "Gate not met yet"}
                </Tag>
              </span>
            </Tooltip>
          }
        />
        <CardBody data-tour="quota-activity">
          <MeasureList measures={card.activity} line={gateLine} links={links} />
          <p className="pt-2 text-xs text-fg-subtle">Counted {quotaWindow(card.window_start, card.window_end)}. The Activity tab counts the period it is set to: set it to these dates to compare.</p>
        </CardBody>
      </Card>
    </div>
  );
}
